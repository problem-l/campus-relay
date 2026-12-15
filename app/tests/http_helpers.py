"""HTTP 级测试公共辅助：临时 SQLite + 线程 HTTP 服务 + 统一信封/错误码断言。

设计要点（零外部依赖，仅标准库）：
* 每个测试都在独立临时目录中由 ``app.server.create_http_server`` 新建数据库并自动灌入
  确定性演示剧本，结束后 ``shutdown()`` / ``server_close()`` 并清理临时目录，
  绝不读写仓库默认的 ``app/data/*.db``；
* ``request`` 通过 ``http.client`` 发真实 HTTP 请求并解析统一信封
  ``{ok, data}`` / ``{ok, error}``，支持状态码与错误码断言；
* 提供登录 / 演示切换 / 注册 / 重置 / 临时库查询等便捷方法，供 TC-01～TC-12
  与契约回归测试复用。
"""

from __future__ import annotations

import http.client
import json
import tempfile
import threading
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import DEMO_PASSWORD
from app.db import open_db
from app.server import create_http_server

# design/05 第九节冻结的重置后 10 张表基线行数。
BASELINE_TABLE_COUNTS = {
    "users": 8,
    "campus_locations": 10,
    "orders": 16,
    "runner_applications": 5,
    "fund_transactions": 39,
    "credit_logs": 21,
    "reviews": 7,
    "disputes": 1,
    "order_logs": 55,
    "pricing_rules": 1,
}

# design/05 第九节冻结的重置后订单状态分布。
BASELINE_ORDER_STATUS_COUNTS = {
    "PENDING": 4,
    "ACCEPTED": 1,
    "PICKED_UP": 1,
    "DELIVERED": 1,
    "DISPUTED": 1,
    "COMPLETED": 7,
    "CANCELLED": 1,
}

DEMO_ACCOUNTS = (
    "admin01",
    "stu_zhang",
    "stu_li",
    "stu_low",
    "run_top",
    "run_norm",
    "run_watch",
    "run_frozen",
)

DEFAULT_TIMEOUT = 30.0


@dataclass
class HttpResponse:
    """一次 HTTP 请求的结果快照。"""

    status: int
    headers: dict[str, str]
    text: str
    payload: Any

    @property
    def ok(self) -> bool | None:
        """统一信封中的 ``ok`` 布尔值；非信封响应返回 None。"""
        if isinstance(self.payload, dict) and "ok" in self.payload:
            return bool(self.payload["ok"])
        return None

    @property
    def data(self) -> Any:
        """成功信封中的 ``data``（失败信封返回 None）。"""
        if isinstance(self.payload, dict) and self.payload.get("ok") is True:
            return self.payload.get("data")
        return None

    @property
    def error(self) -> dict | None:
        """失败信封中的 ``error`` 对象（成功信封返回 None）。"""
        if isinstance(self.payload, dict) and self.payload.get("ok") is False:
            error = self.payload.get("error")
            return error if isinstance(error, dict) else None
        return None

    @property
    def error_code(self) -> str | None:
        error = self.error
        return error.get("code") if error else None

    @property
    def error_message(self) -> str | None:
        error = self.error
        return error.get("message") if error else None


class HttpTestCase(unittest.TestCase):
    """HTTP 级测试基类：每个测试一个独立的临时库 + 后台线程 HTTP 服务。"""

    maxDiff = None

    # ------------------------------------------------------------------ 生命周期
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory(prefix="campus_relay_http_test_")
        # addCleanup 按 LIFO 执行：先停服务、再关测试连接、最后删除临时目录。
        self.addCleanup(self._tmpdir.cleanup)
        self.tmp_dir = Path(self._tmpdir.name)
        self.db_path = self.tmp_dir / "campus_relay_http_test.db"

        self._connections: list = []
        self._db_conn = None
        self.addCleanup(self._close_connections)

        # auto_seed=True：空库自动灌入确定性演示剧本，不触碰 app/data/*.db。
        self.server = create_http_server(
            db_path=self.db_path, host="127.0.0.1", port=0, auto_seed=True
        )
        self.host = "127.0.0.1"
        self.port = int(self.server.server_address[1])
        self._serve_thread = threading.Thread(
            target=self.server.serve_forever,
            kwargs={"poll_interval": 0.02},
            name="campus-relay-test-http",
            daemon=True,
        )
        self.addCleanup(self._stop_server)
        self._serve_thread.start()

    def _stop_server(self) -> None:
        try:
            if self._serve_thread.is_alive():
                self.server.shutdown()
        finally:
            if self._serve_thread.ident is not None:
                self._serve_thread.join(timeout=10.0)
            try:
                self.server.server_close()
            except OSError:
                pass

    def _close_connections(self) -> None:
        for conn in reversed(self._connections):
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - 清理阶段吞掉关闭异常
                pass
        self._connections.clear()
        self._db_conn = None

    # ------------------------------------------------------------------ 临时库访问
    def open_connection(self):
        """打开一条指向本测试临时库的独立连接（测试结束自动关闭）。"""
        conn = open_db(self.db_path)
        self._connections.append(conn)
        return conn

    @property
    def db(self):
        """供断言使用的共享临时库连接（惰性创建）。"""
        if self._db_conn is None:
            self._db_conn = self.open_connection()
        return self._db_conn

    def fetch_one(self, sql: str, params: tuple = ()):
        return self.db.execute(sql, params).fetchone()

    def fetch_all(self, sql: str, params: tuple = ()):
        return self.db.execute(sql, params).fetchall()

    def scalar(self, sql: str, params: tuple = ()):
        row = self.fetch_one(sql, params)
        return None if row is None else row[0]

    def db_user(self, student_no: str):
        row = self.fetch_one(
            "SELECT * FROM users WHERE student_no = ?", (student_no,)
        )
        self.assertIsNotNone(row, f"用户 {student_no} 不存在")
        return row

    def db_order(self, order_id: int):
        row = self.fetch_one("SELECT * FROM orders WHERE id = ?", (order_id,))
        self.assertIsNotNone(row, f"订单 {order_id} 不存在")
        return row

    def db_pool_balance(self, account_scope: str) -> float:
        rows = self.fetch_one(
            "SELECT COALESCE(SUM(amount), 0.0) FROM fund_transactions WHERE account_scope = ?",
            (account_scope,),
        )
        return round(float(rows[0]), 2)

    def table_counts(self) -> dict[str, int]:
        return {
            table: int(self.scalar(f"SELECT COUNT(*) FROM {table}"))
            for table in BASELINE_TABLE_COUNTS
        }

    def order_status_counts(self) -> dict[str, int]:
        rows = self.fetch_all("SELECT status, COUNT(*) FROM orders GROUP BY status")
        return {str(row[0]): int(row[1]) for row in rows}

    # ------------------------------------------------------------------ HTTP 请求
    def raw_request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        body: Any = None,
        raw_body: str | bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> HttpResponse:
        """发送真实 HTTP 请求并返回状态码/响应文本/JSON 载荷（不做断言）。

        可在工作线程中并发调用；``raw_body`` 优先于 ``body``，用于构造非法 JSON
        或非 object 请求体。
        """
        connection = http.client.HTTPConnection(self.host, self.port, timeout=timeout)
        request_headers: dict[str, str] = {"Accept": "application/json"}
        data: bytes | None = None
        if raw_body is not None:
            data = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
        elif body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        if data is not None:
            request_headers["Content-Type"] = "application/json; charset=utf-8"
        if token is not None:
            request_headers["X-Session-Token"] = token
        if headers:
            request_headers.update(headers)
        try:
            connection.request(method, path, body=data, headers=request_headers)
            response = connection.getresponse()
            raw = response.read()
            status = response.status
            response_headers = {
                key.lower(): value for key, value in response.getheaders()
            }
        finally:
            connection.close()

        text = raw.decode("utf-8", errors="replace")
        try:
            payload = json.loads(text) if text else None
        except json.JSONDecodeError:
            payload = None
        return HttpResponse(
            status=status, headers=response_headers, text=text, payload=payload
        )

    def assert_api_envelope(
        self, response: HttpResponse, method: str = "", path: str = ""
    ) -> None:
        """校验统一响应信封 {ok,data} / {ok,error} 的必要字段。"""
        prefix = (
            f"{method} {path} 响应不符合统一信封（HTTP {response.status}）："
            f"{response.text[:1000]}"
        )
        self.assertIsInstance(response.payload, dict, msg=prefix)
        self.assertIn("ok", response.payload, msg=prefix)
        self.assertIsInstance(response.payload["ok"], bool, msg=prefix)
        if response.payload["ok"]:
            self.assertIn("data", response.payload, msg=prefix)
        else:
            self.assertIn("error", response.payload, msg=prefix)
            error = response.payload["error"]
            self.assertIsInstance(error, dict, msg=prefix)
            self.assertIsInstance(error.get("code"), str, msg=prefix)
            self.assertTrue(error["code"].strip(), msg=prefix)
            self.assertIsInstance(error.get("message"), str, msg=prefix)
            self.assertTrue(error["message"].strip(), msg=prefix)

    def request(
        self,
        method: str,
        path: str,
        token: str | None = None,
        body: Any = None,
        expect_status: int | None = None,
        expect_error: str | None = None,
        *,
        raw_body: str | bytes | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> HttpResponse:
        """发送请求并解析统一信封；可按需断言 HTTP 状态码与错误码。"""
        response = self.raw_request(
            method,
            path,
            token=token,
            body=body,
            raw_body=raw_body,
            timeout=timeout,
        )
        if expect_status is not None:
            self.assertEqual(
                response.status,
                expect_status,
                msg=(
                    f"{method} {path} 期望 HTTP {expect_status}，实际 {response.status}；"
                    f"响应：{response.text[:1000]}"
                ),
            )
        self.assert_api_envelope(response, method, path)
        if expect_error is not None:
            self.assertIs(
                response.ok,
                False,
                msg=f"{method} {path} 期望错误 {expect_error}，实际成功：{response.text[:500]}",
            )
            self.assertEqual(
                response.error_code,
                expect_error,
                msg=(
                    f"{method} {path} 期望错误码 {expect_error}，实际 "
                    f"{response.error_code}：{response.text[:1000]}"
                ),
            )
        return response

    def assert_error(
        self, response: HttpResponse, status: int, code: str
    ) -> HttpResponse:
        """对已发出的响应断言 HTTP 状态码与统一错误码。"""
        self.assertEqual(
            response.status,
            status,
            msg=f"期望 HTTP {status}，实际 {response.status}：{response.text[:1000]}",
        )
        self.assertIs(
            response.ok,
            False,
            msg=f"期望失败信封 {code}，实际：{response.text[:1000]}",
        )
        self.assertEqual(
            response.error_code,
            code,
            msg=f"期望错误码 {code}，实际 {response.error_code}：{response.text[:1000]}",
        )
        return response

    # ------------------------------------------------------------------ 业务便捷方法
    def login_session(self, student_no: str, password: str = DEMO_PASSWORD) -> dict:
        """账号密码登录，返回 data = {token, user}。"""
        response = self.request(
            "POST",
            "/api/auth/login",
            body={"student_no": student_no, "password": password},
            expect_status=200,
        )
        data = response.data
        self.assertIsInstance(data, dict)
        self.assertIsInstance(data.get("token"), str)
        self.assertTrue(data["token"], "登录响应缺少 token")
        self.assertIsInstance(data.get("user"), dict)
        return data

    def login(self, student_no: str, password: str = DEMO_PASSWORD) -> str:
        """账号密码登录并返回 Token。"""
        return self.login_session(student_no, password)["token"]

    def demo_switch_session(self, student_no: str) -> dict:
        """演示身份切换，返回 data = {token, user}。"""
        response = self.request(
            "POST",
            "/api/auth/demo-switch",
            body={"student_no": student_no},
            expect_status=200,
        )
        data = response.data
        self.assertIsInstance(data, dict)
        self.assertIsInstance(data.get("token"), str)
        self.assertTrue(data["token"], "演示切换响应缺少 token")
        self.assertIsInstance(data.get("user"), dict)
        return data

    def demo_switch(self, student_no: str) -> str:
        """演示身份切换并返回 Token。"""
        return self.demo_switch_session(student_no)["token"]

    def register(
        self, student_no: str, name: str, password: str = "Passw0rd!"
    ) -> dict:
        """注册普通用户（201），返回 data = {token, user}。"""
        response = self.request(
            "POST",
            "/api/auth/register",
            body={"student_no": student_no, "name": name, "password": password},
            expect_status=201,
        )
        data = response.data
        self.assertIsInstance(data, dict)
        self.assertIsInstance(data.get("token"), str)
        self.assertIsInstance(data.get("user"), dict)
        return data

    def me(self, token: str) -> dict:
        """GET /api/auth/me，返回 User 字典。"""
        response = self.request("GET", "/api/auth/me", token=token, expect_status=200)
        data = response.data
        self.assertIsInstance(data, dict)
        return data

    def get_order(self, token: str, order_id: int) -> dict:
        """GET /api/orders/{id}，返回 OrderDetail 字典。"""
        response = self.request(
            "GET", f"/api/orders/{order_id}", token=token, expect_status=200
        )
        data = response.data
        self.assertIsInstance(data, dict)
        return data

    def reset_demo(self, check_counts: bool = True) -> dict:
        """POST /api/demo/reset（公开）；默认校验 10 表基线行数。"""
        response = self.request("POST", "/api/demo/reset", expect_status=200)
        data = response.data
        self.assertIsInstance(data, dict)
        self.assertIs(data.get("reset"), True)
        if check_counts:
            self.assertEqual(data.get("counts"), BASELINE_TABLE_COUNTS)
        return data

    def block_until(self, predicate, timeout: float = 5.0, interval: float = 0.05):
        """轮询等待某个条件成立（少量测试在重置后等待时间推进时使用）。"""
        import time

        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            value = predicate()
            if value:
                return value
            time.sleep(interval)
        return predicate()


__all__ = [
    "BASELINE_TABLE_COUNTS",
    "BASELINE_ORDER_STATUS_COUNTS",
    "DEMO_ACCOUNTS",
    "HttpResponse",
    "HttpTestCase",
]
