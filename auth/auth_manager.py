# auth/auth_manager.py

import hashlib
import os
import re
import secrets
import time
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Set

import bcrypt

from memory.storage import SQLiteRepository, StorageError
from utils.logger import logger

ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "user": {
        "workflow:execute",
        "tool:web_search",
        "tool:document_search",
        "tool:github_analysis",
        "audit:export_own",
        "data:delete_own",
    },
    "admin": {
        "workflow:execute",
        "tool:web_search",
        "tool:document_search",
        "tool:github_analysis",
        "tool:sensitive",
        "audit:export_own",
        "audit:export_all",
        "workflow:view_all",
        "data:delete_own",
        "admin:manage_users",
    },
}

_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,32}$")


class AuthError(Exception):
    """Raised on invalid authentication credentials or registration errors."""


class PermissionDeniedError(PermissionError):
    """Raised when an authenticated or anonymous caller lacks required RBAC permission."""


class AuthManager:
    """Manages user registration, bcrypt password verification, sessions, and RBAC."""

    def __init__(
        self,
        repository: Optional[SQLiteRepository] = None,
        db_path: str = ":memory:",
        session_ttl_seconds: int = 3600,
        max_failed_attempts: int = 5,
        lockout_seconds: int = 60,
    ):
        self.repository = repository or SQLiteRepository(db_path=db_path)
        self.session_ttl_seconds = max(60, session_ttl_seconds)
        self.max_failed_attempts = max(1, max_failed_attempts)
        self.lockout_seconds = max(1, lockout_seconds)
        self._failed_attempts: Dict[str, List[float]] = {}
        self.bootstrap_admin_from_env()

    @staticmethod
    def _hash_password(password: str) -> str:
        """Hash plaintext password using bcrypt with a random per-password salt."""
        salt = bcrypt.gensalt(rounds=12)
        hashed: bytes = bcrypt.hashpw(password.encode("utf-8"), salt)
        return hashed.decode("utf-8")

    @staticmethod
    def _verify_password(password: str, password_hash: str) -> bool:
        """Verify plaintext password against stored bcrypt hash."""
        try:
            return bool(
                bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
            )
        except ValueError:
            return False

    @staticmethod
    def _hash_token(session_token: str) -> str:
        """Hash session token with SHA-256 and optional server pepper before DB storage."""
        pepper = os.getenv("AGENTFORGE_SESSION_SECRET", "")
        payload = f"{pepper}:{session_token}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    @staticmethod
    def validate_username(username: str) -> str:
        """Validate username format."""
        clean = (username or "").strip()
        if not _USERNAME_PATTERN.match(clean):
            raise AuthError(
                "Username must be 3-32 characters (letters, digits, '.', '_', '-')."
            )
        return clean

    @staticmethod
    def validate_password(password: str) -> str:
        """Validate minimum password complexity."""
        if not password or len(password) < 8:
            raise AuthError("Password must be at least 8 characters long.")
        if len(password.encode("utf-8")) > 72:
            raise AuthError("Password must not exceed 72 bytes.")
        return password

    def has_any_users(self) -> bool:
        """Return True if at least one user account exists."""
        return self.repository.count_users() > 0

    def bootstrap_admin_from_env(self) -> Optional[Dict[str, Any]]:
        """Optionally create initial admin only when explicitly configured via env vars."""
        if self.has_any_users():
            return None
        admin_user = os.getenv("AGENTFORGE_ADMIN_USERNAME", "").strip()
        admin_pass = os.getenv("AGENTFORGE_ADMIN_PASSWORD", "")
        if not admin_user or not admin_pass:
            return None
        return self.register_user(
            username=admin_user,
            password=admin_pass,
            role="admin",
            allow_admin_seed=True,
        )

    def register_user(
        self,
        username: str,
        password: str,
        role: str = "user",
        *,
        actor_session_token: Optional[str] = None,
        allow_admin_seed: bool = False,
    ) -> Dict[str, Any]:
        """
        Register a new user.

        Self-registration is restricted to 'user' role unless this is the initial
        first-user admin setup or authorized by an existing admin session.
        """
        clean_username = self.validate_username(username)
        clean_password = self.validate_password(password)

        if role not in ROLE_PERMISSIONS:
            raise AuthError(f"Unsupported role '{role}'.")

        if role == "admin":
            is_initial_setup = allow_admin_seed and not self.has_any_users()
            if not is_initial_setup:
                actor = self.validate_session(actor_session_token)
                if not actor or actor.get("role") != "admin":
                    raise PermissionDeniedError(
                        "Admin privileges required to create an admin account."
                    )

        user_id = str(uuid.uuid4())
        created_at = datetime.now().isoformat()
        password_hash = self._hash_password(clean_password)

        try:
            self.repository.create_user(
                user_id=user_id,
                username=clean_username,
                password_hash=password_hash,
                role=role,
                created_at=created_at,
            )
        except StorageError as exc:
            raise AuthError(str(exc)) from exc

        logger.info(
            f"[AuthManager] Registered user '{clean_username}' with role '{role}'."
        )
        return {
            "id": user_id,
            "username": clean_username,
            "role": role,
            "created_at": created_at,
            "is_active": True,
        }

    def _is_locked_out(self, username: str) -> bool:
        """Check whether recent failed logins exceed lockout threshold."""
        now = time.time()
        attempts = [
            ts
            for ts in self._failed_attempts.get(username, [])
            if now - ts < self.lockout_seconds
        ]
        self._failed_attempts[username] = attempts
        return len(attempts) >= self.max_failed_attempts

    def login(self, username: str, password: str) -> Dict[str, Any]:
        """Authenticate credentials and issue a time-bounded session token."""
        clean_username = (username or "").strip()
        if not clean_username or not password:
            raise AuthError("Username and password are required.")

        if self._is_locked_out(clean_username):
            raise AuthError(
                "Too many failed login attempts. Please wait and try again."
            )

        user = self.repository.get_user_by_username(clean_username)
        if not user or not self._verify_password(password, user["password_hash"]):
            self._failed_attempts.setdefault(clean_username, []).append(time.time())
            raise AuthError("Invalid username or password.")

        if not user.get("is_active"):
            raise AuthError("User account is disabled.")

        self._failed_attempts.pop(clean_username, None)

        raw_token = secrets.token_urlsafe(32)
        now = datetime.now()
        expires_at = now + timedelta(seconds=self.session_ttl_seconds)
        self.repository.save_session(
            token_hash=self._hash_token(raw_token),
            user_id=user["id"],
            username=user["username"],
            role=user["role"],
            created_at=now.isoformat(),
            expires_at=expires_at.isoformat(),
        )
        logger.info(f"[AuthManager] User '{user['username']}' signed in.")
        return {
            "session_token": raw_token,
            "user": {
                "id": user["id"],
                "username": user["username"],
                "role": user["role"],
            },
            "expires_at": expires_at.isoformat(),
        }

    def validate_session(
        self, session_token: Optional[str]
    ) -> Optional[Dict[str, Any]]:
        """Validate session token, returning active user metadata or None."""
        if not session_token:
            return None
        token_hash = self._hash_token(session_token)
        session = self.repository.get_session(token_hash)
        if not session:
            return None

        if not session.get("is_active"):
            self.repository.delete_session(token_hash)
            return None

        if datetime.fromisoformat(session["expires_at"]) <= datetime.now():
            self.repository.delete_session(token_hash)
            return None

        return {
            "id": session["user_id"],
            "username": session["username"],
            "role": session["role"],
            "expires_at": session["expires_at"],
        }

    def logout(self, session_token: Optional[str]) -> None:
        """Invalidate the current session token."""
        if session_token:
            self.repository.delete_session(self._hash_token(session_token))

    def has_permission(self, session_token: Optional[str], permission: str) -> bool:
        """Return True if session belongs to an active user holding permission."""
        user = self.validate_session(session_token)
        if not user:
            return False
        role = user.get("role", "")
        return permission in ROLE_PERMISSIONS.get(role, set())

    def require_permission(
        self, session_token: Optional[str], permission: str
    ) -> Dict[str, Any]:
        """Verify active session and RBAC permission or raise PermissionDeniedError."""
        user = self.validate_session(session_token)
        if not user:
            raise PermissionDeniedError("Authentication required.")
        role = user.get("role", "")
        if permission not in ROLE_PERMISSIONS.get(role, set()):
            raise PermissionDeniedError(
                f"Role '{role}' does not have permission '{permission}'."
            )
        return user

    def list_users(self, actor_session_token: Optional[str]) -> List[Dict[str, Any]]:
        """Admin-only listing of registered users (without password hashes)."""
        self.require_permission(actor_session_token, "admin:manage_users")
        return self.repository.list_users()

    def set_user_active(
        self,
        actor_session_token: Optional[str],
        target_username: str,
        is_active: bool,
    ) -> bool:
        """Admin-only enable/disable user account; revokes sessions if disabled."""
        actor = self.require_permission(actor_session_token, "admin:manage_users")
        if actor["username"] == target_username and not is_active:
            raise AuthError("Administrators cannot disable their own account.")
        target = self.repository.get_user_by_username(target_username)
        if not target:
            return False
        updated = self.repository.update_user_role_or_status(
            target_username, is_active=is_active
        )
        if updated and not is_active:
            self.repository.delete_user_sessions(target["id"])
        return updated

    def update_user_role(
        self,
        actor_session_token: Optional[str],
        target_username: str,
        new_role: str,
    ) -> bool:
        """Admin-only user role update."""
        actor = self.require_permission(actor_session_token, "admin:manage_users")
        if new_role not in ROLE_PERMISSIONS:
            raise AuthError(f"Unsupported role '{new_role}'.")
        if actor["username"] == target_username and new_role != "admin":
            raise AuthError("Administrators cannot demote their own account.")
        return self.repository.update_user_role_or_status(
            target_username, role=new_role
        )
