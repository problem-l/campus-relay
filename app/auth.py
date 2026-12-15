"""双轨认证、密码哈希、Session 会话管理与敏感字段脱敏工具。"""

import hashlib
import hmac
import secrets
import sqlite3
import threading

from app.config import (
    ACTIVE_CREATOR_STATUSES,
    ACTIVE_RUNNER_STATUSES,
    PBKDF2_ITERATIONS,
    get_credit_tier,
)
from app.errors import AppError


def hash_password(password: str) -> str:
    """使用 PBKDF2-HMAC-SHA256 加盐哈希口令。"""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        PBKDF2_ITERATIONS,
    ).hex()
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """常量时间比对口令哈希。"""
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    iterations = int(parts[1])
    salt = parts[2]
    expected = parts[3]
    actual = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(actual, expected)


def mask_pickup_code(code: str) -> str:
    """生成取件码脱敏摘要，隐藏中间核心数字。"""
    cleaned = code.strip()
    if not cleaned:
        return "****"
    if "-" in cleaned:
        segments = cleaned.split("-")
        if len(segments) >= 3:
            return f"{segments[0]}-****-{segments[-1]}"
    if len(cleaned) <= 2:
        return "*" * len(cleaned)
    return f"{cleaned[0]}****{cleaned[-1]}"


class SessionStore:
    """线程安全的服务端内存会话表。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tokens: dict[str, int] = {}

    def issue(self, user_id: int) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._tokens[token] = user_id
        return token

    def get_user_id(self, token: str | None) -> int | None:
        if not token:
            return None
        with self._lock:
            return self._tokens.get(token)

    def revoke(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            self._tokens.pop(token, None)

    def clear(self) -> None:
        with self._lock:
            self._tokens.clear()


def authenticate_request(
    token: str | None,
    conn: sqlite3.Connection,
    session_store: SessionStore,
) -> sqlite3.Row:
    """校验 X-Session-Token 并返回最新用户行。"""
    user_id = session_store.get_user_id(token)
    if user_id is None:
        raise AppError(401, "UNAUTHORIZED", "请先登录后再执行此操作")
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        session_store.revoke(token)
        raise AppError(401, "UNAUTHORIZED", "会话已失效，请重新登录")
    return row


def require_admin(user: sqlite3.Row) -> None:
    """校验管理员权限。"""
    if user["role"] != "admin":
        raise AppError(403, "FORBIDDEN", "仅平台管理员可执行此操作")


def require_approved_runner(user: sqlite3.Row) -> None:
    """校验已通过实名审核的骑手身份。"""
    if user["role"] == "admin" or user["runner_status"] != "APPROVED":
        raise AppError(403, "RUNNER_NOT_APPROVED", "仅已完成实名认证的校园骑手可操作")


def count_active_orders(conn: sqlite3.Connection, user_id: int) -> tuple[int, int]:
    """统计用户当前在途接单数与在途发单数。"""
    runner_placeholders = ",".join("?" for _ in ACTIVE_RUNNER_STATUSES)
    runner_cnt = conn.execute(
        f"SELECT COUNT(*) FROM orders WHERE runner_id = ? AND status IN ({runner_placeholders})",
        (user_id, *ACTIVE_RUNNER_STATUSES),
    ).fetchone()[0]

    creator_placeholders = ",".join("?" for _ in ACTIVE_CREATOR_STATUSES)
    creator_cnt = conn.execute(
        f"SELECT COUNT(*) FROM orders WHERE creator_id = ? AND status IN ({creator_placeholders})",
        (user_id, *ACTIVE_CREATOR_STATUSES),
    ).fetchone()[0]
    return int(runner_cnt), int(creator_cnt)


def serialize_user(conn: sqlite3.Connection, user: sqlite3.Row) -> dict:
    """序列化脱敏用户信息与当前信用档位权益。"""
    tier = get_credit_tier(user["credit_score"])
    active_runner_cnt, active_creator_cnt = count_active_orders(conn, user["id"])
    return {
        "id": user["id"],
        "student_no": user["student_no"],
        "name": user["name"],
        "role": user["role"],
        "runner_status": user["runner_status"],
        "credit_score": user["credit_score"],
        "credit_tier": tier["tier"],
        "max_active_orders": tier["max_active_orders"],
        "is_high_credit": tier["is_high_credit"],
        "balance": round(float(user["balance"]), 2),
        "preferred_pickup_id": user["preferred_pickup_id"],
        "preferred_drop_id": user["preferred_drop_id"],
        "is_demo": bool(user["is_demo"]),
        "active_runner_orders": active_runner_cnt,
        "active_creator_orders": active_creator_cnt,
        "created_at": user["created_at"],
    }
