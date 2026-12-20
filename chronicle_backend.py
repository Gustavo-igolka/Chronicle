from __future__ import annotations

import ctypes
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

SUPABASE_URL = "https://ljljtvywrmkmamhzyqha.supabase.co"
SUPABASE_PUBLISHABLE_KEY = "sb_publishable_1Sl3av1ub0piHKAM54BFDg_8wJ8hAF6"
SESSION_FILE = Path(os.getenv("APPDATA", str(Path.home()))) / "Chronicle" / "auth_session.bin"
PROFILE_FIELDS = "id,username,display_name,avatar_url,bio,status_text"


class BackendError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.c_ulong),
        ("pbData", ctypes.POINTER(ctypes.c_byte)),
    ]


def _dpapi_transform(data: bytes, decrypt: bool = False) -> bytes:
    if os.name != "nt":
        raise OSError("Windows DPAPI is unavailable")
    source = ctypes.create_string_buffer(data)
    source_blob = DATA_BLOB(
        len(data),
        ctypes.cast(source, ctypes.POINTER(ctypes.c_byte)),
    )
    result_blob = DATA_BLOB()
    from ctypes import wintypes

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DATA_BLOB), wintypes.LPCWSTR, ctypes.POINTER(DATA_BLOB),
        wintypes.LPVOID, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB), ctypes.POINTER(wintypes.LPWSTR),
        ctypes.POINTER(DATA_BLOB), wintypes.LPVOID, wintypes.LPVOID,
        wintypes.DWORD, ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    if decrypt:
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(source_blob), None, None, None, None, 0x1,
            ctypes.byref(result_blob),
        )
    else:
        ok = crypt32.CryptProtectData(
            ctypes.byref(source_blob), "Chronicle session", None, None, None, 0x1,
            ctypes.byref(result_blob),
        )
    if not ok:
        raise OSError(ctypes.get_last_error(), "Windows could not protect the Chronicle session")
    try:
        return ctypes.string_at(result_blob.pbData, result_blob.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(result_blob.pbData, ctypes.c_void_p))


class ChronicleBackend:
    """Small Supabase Auth + profile client. No service-role key is used."""

    def __init__(self):
        self.access_token = ""
        self.refresh_token = ""
        self.user_id = ""
        self.email = ""
        self.user_metadata: dict[str, Any] = {}
        self.profile: dict[str, Any] = {}

    @property
    def is_authenticated(self) -> bool:
        return bool(self.access_token and self.user_id)

    def _request(
        self,
        path: str,
        method: str = "GET",
        payload: dict[str, Any] | None = None,
        access_token: str = "",
        prefer: str = "",
    ) -> Any:
        url = f"{SUPABASE_URL}{path}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "apikey": SUPABASE_PUBLISHABLE_KEY,
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "Chronicle/0.9 (RKC Studio)",
        }
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        else:
            headers["Authorization"] = f"Bearer {SUPABASE_PUBLISHABLE_KEY}"
        if prefer:
            headers["Prefer"] = prefer
        request = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(request, timeout=12) as response:
                raw = response.read(2 * 1024 * 1024)
        except urllib.error.HTTPError as error:
            raw = error.read(64 * 1024)
            try:
                detail = json.loads(raw.decode("utf-8", errors="replace"))
                message = (
                    detail.get("msg") or detail.get("message")
                    or detail.get("error_description") or detail.get("error")
                    or f"HTTP {error.code}"
                )
            except (ValueError, AttributeError):
                message = f"HTTP {error.code}"
            raise BackendError(str(message), error.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            reason = getattr(error, "reason", error)
            raise BackendError(f"Не удалось связаться с Chronicle Backend: {reason}") from None
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None

    def _save_refresh_token(self, token: str) -> None:
        if os.name != "nt":
            self.refresh_token = token
            return
        SESSION_FILE.parent.mkdir(parents=True, exist_ok=True)
        encrypted = _dpapi_transform(token.encode("utf-8"))
        temporary = SESSION_FILE.with_suffix(".bin.tmp")
        temporary.write_bytes(encrypted)
        temporary.replace(SESSION_FILE)
        self.refresh_token = token

    def _load_refresh_token(self) -> str:
        if os.name != "nt" or not SESSION_FILE.is_file():
            return ""
        try:
            encrypted = SESSION_FILE.read_bytes()
            if not encrypted or len(encrypted) > 64 * 1024:
                return ""
            return _dpapi_transform(encrypted, decrypt=True).decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    def _clear_saved_session(self) -> None:
        self.refresh_token = ""
        if os.name == "nt":
            try:
                SESSION_FILE.unlink(missing_ok=True)
            except OSError:
                pass

    def _accept_auth_response(self, data: dict[str, Any]) -> None:
        access = str(data.get("access_token") or "")
        refresh = str(data.get("refresh_token") or "")
        user = data.get("user") or {}
        user_id = str(user.get("id") or "")
        if not access or not refresh or not user_id:
            raise BackendError(
                "Аккаунт создан, но сессия ещё не выдана. Подтверди адрес электронной почты, "
                "затем войди в Chronicle."
            )
        self.access_token = access
        self.user_id = user_id
        self.email = str(user.get("email") or "")
        metadata = user.get("user_metadata") or {}
        self.user_metadata = metadata if isinstance(metadata, dict) else {}
        self._save_refresh_token(refresh)

    def sign_up(
        self, email: str, password: str, username: str = "", display_name: str = ""
    ) -> dict[str, Any]:
        data = self._request(
            "/auth/v1/signup",
            "POST",
            {
                "email": email.strip(),
                "password": password,
                "data": {
                    "chronicle_username": username.strip(),
                    "chronicle_display_name": display_name.strip(),
                },
            },
        )
        if not isinstance(data, dict):
            raise BackendError("Supabase вернул неожиданный ответ регистрации.")
        if data.get("access_token"):
            self._accept_auth_response(data)
            self.ensure_profile(username, display_name)
        return data

    def request_password_reset(self, email: str) -> None:
        email = email.strip()
        if not email:
            raise BackendError("Введи электронную почту.")
        self._request("/auth/v1/recover", "POST", {"email": email})

    def complete_password_reset(self, email: str, code: str, new_password: str) -> None:
        email = email.strip()
        code = code.strip()
        if not re.fullmatch(r"\d{6}", code):
            raise BackendError("Код восстановления должен состоять из 6 цифр.")
        if len(new_password) < 6:
            raise BackendError("Новый пароль должен содержать не менее 6 символов.")
        data = self._request(
            "/auth/v1/verify",
            "POST",
            {"email": email, "token": code, "type": "recovery"},
        )
        if not isinstance(data, dict):
            raise BackendError("Supabase вернул неожиданный ответ восстановления.")
        self._accept_auth_response(data)
        self._request(
            "/auth/v1/user",
            "PUT",
            {"password": new_password},
            access_token=self.access_token,
        )

    def sign_in(self, email: str, password: str) -> dict[str, Any]:
        data = self._request(
            "/auth/v1/token?grant_type=password",
            "POST",
            {"email": email.strip(), "password": password},
        )
        if not isinstance(data, dict):
            raise BackendError("Supabase вернул неожиданный ответ входа.")
        self._accept_auth_response(data)
        self.ensure_profile(
            str(self.user_metadata.get("chronicle_username") or ""),
            str(self.user_metadata.get("chronicle_display_name") or ""),
        )
        return data

    def restore_session(self) -> bool:
        token = self._load_refresh_token()
        if not token:
            return False
        try:
            data = self._request(
                "/auth/v1/token?grant_type=refresh_token",
                "POST",
                {"refresh_token": token},
            )
        except BackendError as error:
            if error.status in (400, 401, 403):
                self._clear_saved_session()
                return False
            raise
        if not isinstance(data, dict):
            self._clear_saved_session()
            return False
        self._accept_auth_response(data)
        self.ensure_profile()
        return True

    def sign_out(self) -> None:
        token = self.access_token
        try:
            if token:
                self._request("/auth/v1/logout", "POST", access_token=token)
        except BackendError:
            pass
        finally:
            self._clear_saved_session()
            self.access_token = ""
            self.user_id = ""
            self.email = ""
            self.profile = {}

    def _profile_request(self) -> list[dict[str, Any]]:
        query = urllib.parse.urlencode({
            "id": f"eq.{self.user_id}",
            "select": PROFILE_FIELDS,
        })
        result = self._request(
            f"/rest/v1/chronicle_profiles?{query}",
            access_token=self.access_token,
        )
        return result if isinstance(result, list) else []

    def ensure_profile(self, username: str = "", display_name: str = "") -> dict[str, Any]:
        username = username or str(self.user_metadata.get("chronicle_username") or "")
        display_name = display_name or str(self.user_metadata.get("chronicle_display_name") or "")
        rows = self._profile_request()
        if rows:
            self.profile = rows[0]
            return self.profile

        email_name = self.email.split("@", 1)[0]
        base = re.sub(r"[^A-Za-z0-9_]+", "_", username.strip() or email_name).strip("_")
        base = base[:16] or "player"
        if len(base) < 3:
            base = f"user_{base}"[:24]
        chosen_display = (display_name.strip() or username.strip() or email_name or "Player")[:40]
        candidates = [base, f"{base}_{self.user_id[:6]}", f"player_{self.user_id[:8]}"]
        last_error: BackendError | None = None
        for candidate in candidates:
            try:
                created = self._request(
                    "/rest/v1/chronicle_profiles",
                    "POST",
                    {
                        "id": self.user_id,
                        "username": candidate[:24],
                        "display_name": chosen_display,
                    },
                    access_token=self.access_token,
                    prefer="return=representation",
                )
                if isinstance(created, list) and created:
                    self.profile = created[0]
                    return self.profile
                rows = self._profile_request()
                if rows:
                    self.profile = rows[0]
                    return self.profile
            except BackendError as error:
                last_error = error
                if error.status != 409:
                    raise
        if last_error:
            raise BackendError(
                "Не удалось подобрать свободный никнейм. Измени его в профиле и попробуй снова."
            ) from None
        raise BackendError("Не удалось создать профиль Chronicle.")

    def update_profile(
        self, username: str, display_name: str, bio: str, status_text: str = ""
    ) -> dict[str, Any]:
        username = username.strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{3,24}", username):
            raise BackendError("Никнейм: 3–24 символа, только латиница, цифры и _ .")
        if len(display_name.strip()) > 40 or len(bio) > 240 or len(status_text) > 80:
            raise BackendError("Слишком длинное поле профиля.")
        query = urllib.parse.urlencode({"id": f"eq.{self.user_id}"})
        result = self._request(
            f"/rest/v1/chronicle_profiles?{query}",
            "PATCH",
            {
                "username": username,
                "display_name": display_name.strip(),
                "bio": bio.strip(),
                "status_text": status_text.strip(),
            },
            access_token=self.access_token,
            prefer="return=representation",
        )
        if isinstance(result, list) and result:
            self.profile = result[0]
            return self.profile
        rows = self._profile_request()
        if rows:
            self.profile = rows[0]
            return self.profile
        raise BackendError("Профиль не удалось обновить.")

    def _social_profiles(self, user_ids: list[str]) -> dict[str, dict[str, Any]]:
        ids = sorted({str(value) for value in user_ids if value})
        if not ids:
            return {}
        query = urllib.parse.urlencode({
            "id": f"in.({','.join(ids)})",
            "select": "id,username,display_name,avatar_url,bio,status_text",
        })
        rows = self._request(
            f"/rest/v1/chronicle_profiles?{query}",
            access_token=self.access_token,
        )
        return {str(row["id"]): row for row in rows if isinstance(row, dict) and row.get("id")}

    def get_social_data(self) -> dict[str, list[dict[str, Any]]]:
        if not self.is_authenticated:
            raise BackendError("Войди в аккаунт Chronicle, чтобы открыть друзей.")
        relation_query = urllib.parse.urlencode({
            "or": f"(requester_id.eq.{self.user_id},addressee_id.eq.{self.user_id})",
            "select": "id,requester_id,addressee_id,status,created_at",
            "order": "created_at.desc",
            "limit": "500",
        })
        relations = self._request(
            f"/rest/v1/chronicle_friendships?{relation_query}",
            access_token=self.access_token,
        )
        block_query = urllib.parse.urlencode({
            "blocker_id": f"eq.{self.user_id}",
            "select": "blocked_id,created_at",
            "order": "created_at.desc",
        })
        blocks = self._request(
            f"/rest/v1/chronicle_blocks?{block_query}",
            access_token=self.access_token,
        )
        relations = relations if isinstance(relations, list) else []
        blocks = blocks if isinstance(blocks, list) else []
        peer_ids = []
        for relation in relations:
            peer_ids.append(
                relation["addressee_id"] if relation["requester_id"] == self.user_id
                else relation["requester_id"]
            )
        peer_ids.extend(str(row.get("blocked_id") or "") for row in blocks)
        profiles = self._social_profiles(peer_ids)
        blocked_ids = {str(row.get("blocked_id")) for row in blocks}
        result: dict[str, list[dict[str, Any]]] = {
            "friends": [], "incoming": [], "outgoing": [], "blocked": []
        }
        for relation in relations:
            peer_id = (
                str(relation["addressee_id"]) if relation["requester_id"] == self.user_id
                else str(relation["requester_id"])
            )
            profile = profiles.get(peer_id)
            if not profile or peer_id in blocked_ids:
                continue
            item = {**profile, "friendship_id": relation["id"], "created_at": relation["created_at"]}
            if relation["status"] == "accepted":
                result["friends"].append(item)
            elif relation["status"] == "pending":
                result["outgoing" if relation["requester_id"] == self.user_id else "incoming"].append(item)
        for row in blocks:
            profile = profiles.get(str(row.get("blocked_id")))
            if profile:
                result["blocked"].append(profile)
        return result

    def search_users(self, username: str) -> list[dict[str, Any]]:
        if not self.is_authenticated:
            raise BackendError("Войди в аккаунт Chronicle, чтобы искать пользователей.")
        term = username.strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{1,24}", term):
            raise BackendError("Для поиска введи никнейм: латиница, цифры или _.")
        query = urllib.parse.urlencode({
            "username": f"ilike.*{term}*",
            "select": "id,username,display_name,avatar_url,bio,status_text",
            "order": "username.asc",
            "limit": "30",
        })
        rows = self._request(
            f"/rest/v1/chronicle_profiles?{query}",
            access_token=self.access_token,
        )
        return [
            row for row in (rows if isinstance(rows, list) else [])
            if str(row.get("id")) != self.user_id
        ]

    def send_friend_request(self, other_user_id: str) -> None:
        if not self.is_authenticated:
            raise BackendError("Сначала войди в аккаунт Chronicle.")
        if not other_user_id or other_user_id == self.user_id:
            raise BackendError("Нельзя отправить заявку самому себе.")
        self._request(
            "/rest/v1/chronicle_friendships",
            "POST",
            {"requester_id": self.user_id, "addressee_id": other_user_id, "status": "pending"},
            access_token=self.access_token,
            prefer="return=minimal",
        )

    def respond_friend_request(self, friendship_id: str, accept: bool) -> None:
        if not self.is_authenticated:
            raise BackendError("Сначала войди в аккаунт Chronicle.")
        query = urllib.parse.urlencode({
            "id": f"eq.{friendship_id}",
            "addressee_id": f"eq.{self.user_id}",
            "status": "eq.pending",
        })
        rows = self._request(
            f"/rest/v1/chronicle_friendships?{query}",
            "PATCH",
            {"status": "accepted" if accept else "declined"},
            access_token=self.access_token,
            prefer="return=representation",
        )
        if not isinstance(rows, list) or not rows:
            raise BackendError("Заявка уже обработана или больше недоступна.")

    def remove_friend(self, friendship_id: str) -> None:
        if not self.is_authenticated:
            raise BackendError("Сначала войди в аккаунт Chronicle.")
        query = urllib.parse.urlencode({
            "id": f"eq.{friendship_id}",
            "or": f"(requester_id.eq.{self.user_id},addressee_id.eq.{self.user_id})",
        })
        self._request(
            f"/rest/v1/chronicle_friendships?{query}",
            "DELETE",
            access_token=self.access_token,
        )

    def block_user(self, other_user_id: str) -> None:
        if not self.is_authenticated:
            raise BackendError("Сначала войди в аккаунт Chronicle.")
        if not other_user_id or other_user_id == self.user_id:
            raise BackendError("Нельзя заблокировать этот аккаунт.")
        self._request(
            "/rest/v1/chronicle_blocks",
            "POST",
            {"blocker_id": self.user_id, "blocked_id": other_user_id},
            access_token=self.access_token,
            prefer="return=minimal",
        )

    def unblock_user(self, other_user_id: str) -> None:
        if not self.is_authenticated:
            raise BackendError("Сначала войди в аккаунт Chronicle.")
        query = urllib.parse.urlencode({
            "blocker_id": f"eq.{self.user_id}",
            "blocked_id": f"eq.{other_user_id}",
        })
        self._request(
            f"/rest/v1/chronicle_blocks?{query}",
            "DELETE",
            access_token=self.access_token,
        )

