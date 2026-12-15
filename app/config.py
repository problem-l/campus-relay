"""全局配置常量、状态枚举与信用档位规则。"""

from datetime import datetime, timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "campus_relay.db"
STATIC_DIR = BASE_DIR / "static"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

PBKDF2_ITERATIONS = 100_000
DEMO_PASSWORD = "Demo@1234"
DEFAULT_INITIAL_BALANCE = 100.0
DEFAULT_CREDIT_SCORE = 85

ORDER_STATUSES = (
    "PENDING",
    "ACCEPTED",
    "PICKED_UP",
    "DELIVERED",
    "COMPLETED",
    "CANCELLED",
    "DISPUTED",
    "RESOLVED_REFUND",
    "RESOLVED_RELEASE",
)

ACTIVE_RUNNER_STATUSES = ("ACCEPTED", "PICKED_UP", "DELIVERED")
ACTIVE_CREATOR_STATUSES = ("PENDING", "ACCEPTED", "PICKED_UP", "DELIVERED", "DISPUTED")
TERMINAL_STATUSES = ("COMPLETED", "CANCELLED", "RESOLVED_REFUND", "RESOLVED_RELEASE")
TIMEOUT_ELIGIBLE_STATUSES = ("ACCEPTED", "PICKED_UP", "DELIVERED")
PICKUP_VISIBLE_STATUSES = ("ACCEPTED", "PICKED_UP", "DELIVERED", "DISPUTED")

PACKAGE_SIZES = ("SMALL", "MEDIUM", "LARGE", "HEAVY")
REASON_TYPES = ("LOST", "DAMAGED", "WRONG_ITEM", "SEVERE_TIMEOUT")
DISPUTE_DECISIONS = ("FULL_REFUND", "PARTIAL_PAYOUT", "REJECT_CLAIM")

DT_FORMAT = "%Y-%m-%d %H:%M:%S"


def now_dt() -> datetime:
    """返回精确到秒的当前本地时间。"""
    return datetime.now().replace(microsecond=0)


def format_dt(dt: datetime) -> str:
    """格式化时间为标准 ISO-8601 本地字符串。"""
    return dt.strftime(DT_FORMAT)


def parse_dt(value: str) -> datetime:
    """解析标准时间字符串。"""
    return datetime.strptime(value, DT_FORMAT)


def now_str() -> str:
    """返回当前时间字符串。"""
    return format_dt(now_dt())


def clamp_credit(score: int) -> int:
    """将信用分截断至 [0, 100] 合法区间。"""
    return max(0, min(100, int(score)))


def get_credit_tier(score: int) -> dict:
    """根据信用分返回骑手等级、在途上限与激励标识。"""
    if score >= 90:
        return {"tier": "优质骑手", "max_active_orders": 3, "is_high_credit": True}
    if score >= 80:
        return {"tier": "正常骑手", "max_active_orders": 2, "is_high_credit": False}
    if score >= 60:
        return {"tier": "观察骑手", "max_active_orders": 1, "is_high_credit": False}
    return {"tier": "冻结禁接", "max_active_orders": 0, "is_high_credit": False}


def add_minutes_str(base_str: str, minutes: int) -> str:
    """在标准时间字符串上增加指定分钟数。"""
    return format_dt(parse_dt(base_str) + timedelta(minutes=minutes))
