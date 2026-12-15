"""SQLite 连接管理、10 张核心表 DDL 与显式 IMMEDIATE 事务包装。"""

from contextlib import contextmanager
from pathlib import Path
import sqlite3

from app.config import DEFAULT_DB_PATH

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS campus_locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL CHECK (category IN ('station', 'dorm', 'teaching')),
    zone TEXT NOT NULL CHECK (zone IN ('EAST', 'WEST', 'SOUTH', 'NORTH')),
    x_coord REAL NOT NULL,
    y_coord REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_no TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    runner_status TEXT NOT NULL DEFAULT 'NONE' CHECK (runner_status IN ('NONE', 'PENDING', 'APPROVED', 'REJECTED')),
    credit_score INTEGER NOT NULL DEFAULT 85 CHECK (credit_score BETWEEN 0 AND 100),
    balance REAL NOT NULL DEFAULT 100.0,
    preferred_pickup_id INTEGER NULL REFERENCES campus_locations(id),
    preferred_drop_id INTEGER NULL REFERENCES campus_locations(id),
    is_demo INTEGER NOT NULL DEFAULT 0 CHECK (is_demo IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runner_applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    real_name TEXT NOT NULL,
    id_card_masked TEXT NOT NULL,
    apply_note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (status IN ('PENDING', 'APPROVED', 'REJECTED')),
    reject_reason TEXT NOT NULL DEFAULT '',
    reviewed_by INTEGER NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    reviewed_at TEXT NULL
);

CREATE TABLE IF NOT EXISTS pricing_rules (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    base_fee REAL NOT NULL DEFAULT 2.0,
    cross_zone_fee REAL NOT NULL DEFAULT 1.0,
    size_fees_json TEXT NOT NULL,
    peak_fee REAL NOT NULL DEFAULT 1.0,
    platform_rate REAL NOT NULL DEFAULT 0.05,
    high_credit_platform_rate REAL NOT NULL DEFAULT 0.02,
    insurance_rate REAL NOT NULL DEFAULT 0.02,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no TEXT NOT NULL UNIQUE,
    creator_id INTEGER NOT NULL REFERENCES users(id),
    runner_id INTEGER NULL REFERENCES users(id),
    pickup_loc_id INTEGER NOT NULL REFERENCES campus_locations(id),
    drop_loc_id INTEGER NOT NULL REFERENCES campus_locations(id),
    package_size TEXT NOT NULL CHECK (package_size IN ('SMALL', 'MEDIUM', 'LARGE', 'HEAVY')),
    is_peak INTEGER NOT NULL DEFAULT 0 CHECK (is_peak IN (0, 1)),
    urgent_tip REAL NOT NULL DEFAULT 0.0,
    pickup_code TEXT NOT NULL DEFAULT '',
    pickup_code_masked TEXT NOT NULL,
    verify_code TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    total_fee REAL NOT NULL,
    platform_fee REAL NOT NULL DEFAULT 0.0,
    insurance_fee REAL NOT NULL DEFAULT 0.0,
    runner_income REAL NOT NULL DEFAULT 0.0,
    pricing_snapshot_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'PENDING' CHECK (
        status IN (
            'PENDING', 'ACCEPTED', 'PICKED_UP', 'DELIVERED',
            'COMPLETED', 'CANCELLED', 'DISPUTED',
            'RESOLVED_REFUND', 'RESOLVED_RELEASE'
        )
    ),
    version INTEGER NOT NULL DEFAULT 1,
    delay_count INTEGER NOT NULL DEFAULT 0,
    pickup_proof TEXT NOT NULL DEFAULT '',
    deadline_at TEXT NOT NULL,
    created_at TEXT NOT NULL,
    accepted_at TEXT NULL,
    picked_up_at TEXT NULL,
    delivered_at TEXT NULL,
    completed_at TEXT NULL
);

CREATE TABLE IF NOT EXISTS order_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id),
    operator_id INTEGER NOT NULL REFERENCES users(id),
    action TEXT NOT NULL,
    from_status TEXT NOT NULL DEFAULT '',
    to_status TEXT NOT NULL,
    remark TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fund_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NULL REFERENCES orders(id),
    user_id INTEGER NULL REFERENCES users(id),
    account_scope TEXT NOT NULL CHECK (account_scope IN ('user', 'runner', 'escrow', 'platform', 'insurance')),
    tx_type TEXT NOT NULL CHECK (
        tx_type IN (
            'ESCROW_FREEZE', 'ESCROW_REFUND', 'RUNNER_SETTLE',
            'PLATFORM_FEE', 'INSURANCE_IN', 'INSURANCE_PAYOUT'
        )
    ),
    amount REAL NOT NULL,
    balance_after REAL NOT NULL DEFAULT 0.0,
    remark TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS disputes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
    claimant_id INTEGER NOT NULL REFERENCES users(id),
    reason_type TEXT NOT NULL CHECK (reason_type IN ('LOST', 'DAMAGED', 'WRONG_ITEM', 'SEVERE_TIMEOUT')),
    evidence_text TEXT NOT NULL,
    runner_reply TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT '' CHECK (decision IN ('', 'FULL_REFUND', 'PARTIAL_PAYOUT', 'REJECT_CLAIM')),
    payout_amount REAL NOT NULL DEFAULT 0.0,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'RESOLVED')),
    resolved_by INTEGER NULL REFERENCES users(id),
    created_at TEXT NOT NULL,
    resolved_at TEXT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
    reviewer_id INTEGER NOT NULL REFERENCES users(id),
    target_user_id INTEGER NOT NULL REFERENCES users(id),
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT NOT NULL DEFAULT '',
    credit_delta INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS credit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    order_id INTEGER NULL REFERENCES orders(id),
    delta INTEGER NOT NULL,
    score_after INTEGER NOT NULL CHECK (score_after BETWEEN 0 AND 100),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_status_created ON orders(status, created_at);
CREATE INDEX IF NOT EXISTS idx_orders_runner_status ON orders(runner_id, status);
CREATE INDEX IF NOT EXISTS idx_orders_creator_status ON orders(creator_id, status);
CREATE INDEX IF NOT EXISTS idx_fund_tx_scope_time ON fund_transactions(account_scope, created_at);
CREATE INDEX IF NOT EXISTS idx_credit_logs_user_time ON credit_logs(user_id, created_at);
"""


def open_db(db_path: Path | str | None = None) -> sqlite3.Connection:
    """打开配置好 WAL、外键约束和 busy_timeout 的 SQLite 连接。"""
    target = Path(db_path) if db_path is not None else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(
        str(target),
        timeout=5.0,
        isolation_level=None,
        check_same_thread=False,
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_schema(db_path: Path | str | None = None) -> None:
    """初始化 WAL 模式并创建 10 张表及索引。"""
    conn = open_db(db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.executescript(SCHEMA_SQL)
    finally:
        conn.close()


@contextmanager
def immediate_tx(conn: sqlite3.Connection):
    """显式 BEGIN IMMEDIATE 写事务，失败自动回滚。"""
    conn.execute("BEGIN IMMEDIATE;")
    try:
        yield conn
        conn.execute("COMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
