"""app/tests 公共测试辅助：独立临时数据库、连接生命周期与统一断言。"""

from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from app.auth import SessionStore
from app.config import ACTIVE_CREATOR_STATUSES, TERMINAL_STATUSES
from app.db import open_db
from app.errors import AppError
from app.seed import reset_demo_database

# 10 张核心表（与 design/02_database_schema.md 一致）。
TABLE_NAMES = (
    "users",
    "campus_locations",
    "orders",
    "runner_applications",
    "fund_transactions",
    "credit_logs",
    "reviews",
    "disputes",
    "order_logs",
    "pricing_rules",
)

# 未完结订单状态（占用托管资金）与终态订单状态。
ACTIVE_ORDER_STATUSES = ACTIVE_CREATOR_STATUSES
TERMINAL_ORDER_STATUSES = TERMINAL_STATUSES


class IsolatedDatabaseTestCase(unittest.TestCase):
    """基线测试基类。

    每个测试都在独立临时目录中重新执行 ``reset_demo_database``：
    * 连接在本测试结束时统一关闭，随后由 tempfile 清理临时目录；
    * 断言失败不会污染其它测试的数据；
    * 不读取、不写入仓库默认的 ``app/data/campus_relay.db``。
    """

    maxDiff = None

    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="campus_relay_test_")
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp_dir = Path(self._tmpdir.name)
        self.db_path = self.tmp_dir / "campus_relay_test.db"
        self.session_store = SessionStore()
        self._connections: list[sqlite3.Connection] = []
        # addCleanup 按 LIFO 执行：先关闭连接，再删除临时目录（Windows 下必须如此）。
        self.addCleanup(self._close_connections)
        reset_demo_database(self.db_path, self.session_store)
        self.conn = self.open_connection()

    # ------------------------------------------------------------------ 连接管理
    def open_connection(self) -> sqlite3.Connection:
        conn = open_db(self.db_path)
        self._connections.append(conn)
        return conn

    def _close_connections(self) -> None:
        for conn in reversed(self._connections):
            try:
                conn.close()
            except sqlite3.Error:
                pass
        self._connections.clear()

    # ------------------------------------------------------------------ 查询辅助
    def fetch_user(self, student_no: str) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM users WHERE student_no = ?", (student_no,)
        ).fetchone()
        self.assertIsNotNone(row, f"用户 {student_no} 不存在")
        return row

    def table_counts(self) -> dict[str, int]:
        return {
            table: int(self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
            for table in TABLE_NAMES
        }

    def order_status_counts(self) -> dict[str, int]:
        rows = self.conn.execute(
            "SELECT status, COUNT(*) FROM orders GROUP BY status"
        ).fetchall()
        return {str(row[0]): int(row[1]) for row in rows}

    # ------------------------------------------------------------------ 断言辅助
    def assert_app_error(self, status_code: int, code: str, func, *args, **kwargs) -> AppError:
        """断言调用抛出指定 HTTP 状态码与错误码的 AppError，并返回异常对象。"""
        with self.assertRaises(AppError) as ctx:
            func(*args, **kwargs)
        exc = ctx.exception
        self.assertEqual(exc.status_code, status_code, f"status_code 不符: {exc}")
        self.assertEqual(exc.code, code, f"error code 不符: {exc}")
        self.assertTrue(str(exc.message).strip(), "错误 message 不应为空")
        return exc

    def assert_conn_clean(self) -> None:
        """断言连接当前没有悬挂的写事务。"""
        self.assertFalse(self.conn.in_transaction, "连接仍处于未提交事务中")
