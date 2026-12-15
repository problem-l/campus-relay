"""校顺达（CampusRelay）HTTP 服务层。

职责：
- 基于标准库 ``ThreadingHTTPServer`` 提供零外部依赖的 REST API 与静态 SPA 托管；
- 每个请求独立打开/关闭 SQLite 连接，会话表 ``SessionStore`` 由所有线程共享；
- 统一响应信封 ``{ok, data}`` / ``{ok, error}``，集中处理 ``AppError``；
- 提供 ``create_http_server`` 工厂供测试线程启动，以及 ``python -m app.server`` 启动入口。
"""

from __future__ import annotations

import argparse
import importlib
import json
import logging
import mimetypes
import os
import re
import socketserver
import sqlite3
import sys
import urllib.parse
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

from app import config
from app.auth import SessionStore, authenticate_request, serialize_user
from app.db import init_schema, open_db
from app.errors import AppError
from app.seed import reset_demo_database

LOGGER = logging.getLogger("campus_relay.server")

# 静态资源目录：默认取 config.STATIC_DIR；测试可覆盖本变量或 config.STATIC_DIR。
_DEFAULT_STATIC_DIR: Path = Path(config.STATIC_DIR)
STATIC_DIR: Path = _DEFAULT_STATIC_DIR

# 请求体大小上限（2 MiB），防止超大请求体耗尽内存。
MAX_BODY_BYTES = 2 * 1024 * 1024

# 重置演示数据后一并返回行数的 10 张表（顺序与 design/05 第三节 counts 一致）。
DEMO_TABLES = (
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

MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".mjs": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".map": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".eot": "application/vnd.ms-fontobject",
}

_BODY_METHODS = frozenset({"POST", "PUT", "PATCH"})

_MODULE_CACHE: dict[str, ModuleType] = {}


def _module(name: str) -> ModuleType:
    """延迟导入业务模块，避免 HTTP 层在业务模块尚未就绪时无法导入。"""
    module = _MODULE_CACHE.get(name)
    if module is None:
        module = importlib.import_module(f"app.modules.{name}")
        _MODULE_CACHE[name] = module
    return module


def _static_dir() -> Path:
    """解析静态资源目录：优先使用被覆盖的模块级 STATIC_DIR，否则跟随 config。"""
    if Path(STATIC_DIR) != _DEFAULT_STATIC_DIR:
        return Path(STATIC_DIR)
    return Path(config.STATIC_DIR)


@dataclass
class RequestContext:
    """一次 API 请求的上下文（独立数据库连接与最新用户行）。"""

    conn: sqlite3.Connection
    user: sqlite3.Row | None
    body: dict
    query: dict[str, list[str]]
    params: dict[str, int]
    db_path: Path | str
    session_store: SessionStore
    token: str | None


# ---------------------------------------------------------------------------
# 各端点处理函数：只做参数转发，业务规则全部位于 app/modules/* 中
# ---------------------------------------------------------------------------


def _handle_register(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").register_user(
        ctx.conn, ctx.session_store, ctx.body
    )


def _handle_login(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").login_user(
        ctx.conn, ctx.session_store, ctx.body
    )


def _handle_logout(ctx: RequestContext) -> dict:
    ctx.session_store.revoke(ctx.token)
    return {}


def _handle_me(ctx: RequestContext) -> dict:
    return serialize_user(ctx.conn, ctx.user)


def _handle_demo_accounts(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").list_demo_accounts(ctx.conn)


def _handle_demo_switch(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").switch_demo_account(
        ctx.conn, ctx.session_store, ctx.body
    )


def _handle_demo_reset(ctx: RequestContext) -> dict:
    # 重置会清空全部会话并重建 10 张表；随后用本请求连接读取各表行数。
    reset_demo_database(ctx.db_path, ctx.session_store)
    counts = {
        table: int(ctx.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
        for table in DEMO_TABLES
    }
    return {"reset": True, "message": "演示数据已重置", "counts": counts}


def _handle_simulate_timeout(ctx: RequestContext) -> Any:
    return _module("m4_disputes").simulate_timeout(
        ctx.conn, ctx.params["order_id"]
    )


def _handle_update_preferences(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").update_preferences(
        ctx.conn, ctx.user, ctx.body
    )


def _handle_credit_logs(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").get_my_credit_logs(ctx.conn, ctx.user)


def _handle_apply_runner(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").submit_runner_application(
        ctx.conn, ctx.user, ctx.body
    )


def _handle_my_runner_applications(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").get_my_runner_applications(ctx.conn, ctx.user)


def _handle_admin_runner_applications(ctx: RequestContext) -> Any:
    raw_status = ctx.query.get("status", [""])[0]
    status_filter = raw_status.strip().upper() or None
    return _module("m1_auth_credit").list_runner_applications_admin(
        ctx.conn, ctx.user, status_filter=status_filter
    )


def _handle_review_runner_application(ctx: RequestContext) -> Any:
    return _module("m1_auth_credit").review_runner_application(
        ctx.conn, ctx.user, ctx.params["app_id"], ctx.body
    )


def _handle_locations(ctx: RequestContext) -> Any:
    return _module("m2_pricing").get_locations(ctx.conn)


def _handle_pricing_rules_get(ctx: RequestContext) -> Any:
    return _module("m2_pricing").get_pricing_rules(ctx.conn)


def _handle_pricing_rules_put(ctx: RequestContext) -> Any:
    return _module("m2_pricing").update_pricing_rules(ctx.conn, ctx.user, ctx.body)


def _handle_quote(ctx: RequestContext) -> Any:
    return _module("m2_pricing").quote_price(ctx.conn, ctx.body)


def _handle_create_order(ctx: RequestContext) -> Any:
    return _module("m2_pricing").create_order(ctx.conn, ctx.user, ctx.body)


def _handle_my_orders(ctx: RequestContext) -> Any:
    return _module("m2_pricing").list_my_orders(ctx.conn, ctx.user)


def _handle_lobby(ctx: RequestContext) -> Any:
    return _module("m3_lobby").list_lobby(ctx.conn, ctx.user)


def _handle_runner_orders(ctx: RequestContext) -> Any:
    return _module("m3_lobby").list_runner_orders(ctx.conn, ctx.user)


def _handle_order_detail(ctx: RequestContext) -> Any:
    return _module("m3_lobby").get_order_detail(
        ctx.conn, ctx.user, ctx.params["order_id"]
    )


def _handle_grab(ctx: RequestContext) -> Any:
    return _module("m3_lobby").grab_order(
        ctx.conn, ctx.user, ctx.params["order_id"], ctx.body
    )


def _handle_abandon(ctx: RequestContext) -> Any:
    return _module("m3_lobby").abandon_order(
        ctx.conn, ctx.user, ctx.params["order_id"]
    )


def _handle_cancel(ctx: RequestContext) -> Any:
    return _module("m2_pricing").cancel_order(
        ctx.conn, ctx.user, ctx.params["order_id"]
    )


def _handle_pickup(ctx: RequestContext) -> Any:
    return _module("m3_fulfillment").pickup_order(
        ctx.conn, ctx.user, ctx.params["order_id"], ctx.body
    )


def _handle_deliver(ctx: RequestContext) -> Any:
    return _module("m3_fulfillment").deliver_order(
        ctx.conn, ctx.user, ctx.params["order_id"]
    )


def _handle_verify(ctx: RequestContext) -> Any:
    return _module("m3_fulfillment").verify_order(
        ctx.conn, ctx.user, ctx.params["order_id"], ctx.body
    )


def _handle_review(ctx: RequestContext) -> Any:
    return _module("m3_fulfillment").review_order(
        ctx.conn, ctx.user, ctx.params["order_id"], ctx.body
    )


def _handle_delay(ctx: RequestContext) -> Any:
    return _module("m4_disputes").apply_delay(
        ctx.conn, ctx.user, ctx.params["order_id"]
    )


def _handle_open_dispute(ctx: RequestContext) -> Any:
    return _module("m4_disputes").open_dispute(ctx.conn, ctx.user, ctx.body)


def _handle_list_disputes(ctx: RequestContext) -> Any:
    return _module("m4_disputes").list_disputes(ctx.conn, ctx.user)


def _handle_reply_dispute(ctx: RequestContext) -> Any:
    return _module("m4_disputes").reply_dispute(
        ctx.conn, ctx.user, ctx.params["dispute_id"], ctx.body
    )


def _handle_resolve_dispute(ctx: RequestContext) -> Any:
    return _module("m4_disputes").resolve_dispute(
        ctx.conn, ctx.user, ctx.params["dispute_id"], ctx.body
    )


def _handle_dashboard(ctx: RequestContext) -> Any:
    return _module("m5_dashboard").get_overview(ctx.conn, ctx.user)


# ---------------------------------------------------------------------------
# 路由表：路径正则 -> HTTP 方法 -> 动作（公开标记与成功状态码）
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RouteAction:
    handler: Callable[[RequestContext], Any]
    public: bool = False
    status: int = 200


ROUTES: list[tuple[re.Pattern[str], dict[str, RouteAction]]] = [
    # ---- 认证与演示控制 ----
    (
        re.compile(r"^/api/auth/register$"),
        {"POST": RouteAction(_handle_register, public=True, status=201)},
    ),
    (
        re.compile(r"^/api/auth/login$"),
        {"POST": RouteAction(_handle_login, public=True)},
    ),
    (
        re.compile(r"^/api/auth/logout$"),
        {"POST": RouteAction(_handle_logout)},
    ),
    (
        re.compile(r"^/api/auth/me$"),
        {"GET": RouteAction(_handle_me)},
    ),
    (
        re.compile(r"^/api/auth/demo-accounts$"),
        {"GET": RouteAction(_handle_demo_accounts, public=True)},
    ),
    (
        re.compile(r"^/api/auth/demo-switch$"),
        {"POST": RouteAction(_handle_demo_switch, public=True)},
    ),
    (
        re.compile(r"^/api/demo/reset$"),
        {"POST": RouteAction(_handle_demo_reset, public=True)},
    ),
    (
        re.compile(r"^/api/demo/orders/(?P<order_id>\d+)/simulate-timeout$"),
        {"POST": RouteAction(_handle_simulate_timeout, public=True)},
    ),
    (
        re.compile(r"^/api/users/me/preferences$"),
        {"PUT": RouteAction(_handle_update_preferences)},
    ),
    (
        re.compile(r"^/api/users/me/credit-logs$"),
        {"GET": RouteAction(_handle_credit_logs)},
    ),
    # ---- M1 骑手申请与审核 ----
    (
        re.compile(r"^/api/runner/applications$"),
        {"POST": RouteAction(_handle_apply_runner, status=201)},
    ),
    (
        re.compile(r"^/api/runner/applications/mine$"),
        {"GET": RouteAction(_handle_my_runner_applications)},
    ),
    (
        re.compile(r"^/api/admin/runner-applications$"),
        {"GET": RouteAction(_handle_admin_runner_applications)},
    ),
    (
        re.compile(r"^/api/admin/runner-applications/(?P<app_id>\d+)/review$"),
        {"POST": RouteAction(_handle_review_runner_application)},
    ),
    # ---- M2 点位、计价与下单 ----
    (
        re.compile(r"^/api/locations$"),
        {"GET": RouteAction(_handle_locations, public=True)},
    ),
    (
        re.compile(r"^/api/pricing/rules$"),
        {
            "GET": RouteAction(_handle_pricing_rules_get, public=True),
            "PUT": RouteAction(_handle_pricing_rules_put),
        },
    ),
    (
        re.compile(r"^/api/pricing/quote$"),
        {"POST": RouteAction(_handle_quote)},
    ),
    (
        re.compile(r"^/api/orders$"),
        {"POST": RouteAction(_handle_create_order, status=201)},
    ),
    # ---- M3 订单（静态子路径必须排在 /api/orders/{id} 之前）----
    (
        re.compile(r"^/api/orders/mine$"),
        {"GET": RouteAction(_handle_my_orders)},
    ),
    (
        re.compile(r"^/api/orders/lobby$"),
        {"GET": RouteAction(_handle_lobby)},
    ),
    (
        re.compile(r"^/api/orders/runner$"),
        {"GET": RouteAction(_handle_runner_orders)},
    ),
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)$"),
        {"GET": RouteAction(_handle_order_detail)},
    ),
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)/grab$"),
        {"POST": RouteAction(_handle_grab)},
    ),
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)/abandon$"),
        {"POST": RouteAction(_handle_abandon)},
    ),
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)/cancel$"),
        {"POST": RouteAction(_handle_cancel)},
    ),
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)/pickup$"),
        {"POST": RouteAction(_handle_pickup)},
    ),
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)/deliver$"),
        {"POST": RouteAction(_handle_deliver)},
    ),
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)/verify$"),
        {"POST": RouteAction(_handle_verify)},
    ),
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)/review$"),
        {"POST": RouteAction(_handle_review, status=201)},
    ),
    # ---- M4 延时、纠纷与仲裁 ----
    (
        re.compile(r"^/api/orders/(?P<order_id>\d+)/delay$"),
        {"POST": RouteAction(_handle_delay)},
    ),
    (
        re.compile(r"^/api/disputes$"),
        {
            "POST": RouteAction(_handle_open_dispute, status=201),
            "GET": RouteAction(_handle_list_disputes),
        },
    ),
    (
        re.compile(r"^/api/disputes/(?P<dispute_id>\d+)/reply$"),
        {"POST": RouteAction(_handle_reply_dispute)},
    ),
    (
        re.compile(r"^/api/admin/disputes/(?P<dispute_id>\d+)/resolve$"),
        {"POST": RouteAction(_handle_resolve_dispute)},
    ),
    # ---- M5 看板 ----
    (
        re.compile(r"^/api/dashboard/overview$"),
        {"GET": RouteAction(_handle_dashboard)},
    ),
]


def resolve_route(method: str, path: str) -> tuple[RouteAction, dict[str, int]]:
    """按方法与路径匹配路由，返回动作与整数化路径参数。"""
    normalized = path
    if len(normalized) > 1 and normalized.endswith("/"):
        normalized = normalized.rstrip("/") or "/"

    path_matched = False
    for pattern, methods in ROUTES:
        match = pattern.match(normalized)
        if match is None:
            continue
        path_matched = True
        action = methods.get(method)
        if action is not None:
            params = {
                key: int(value) for key, value in match.groupdict().items()
            }
            return action, params
    if path_matched:
        raise AppError(405, "METHOD_NOT_ALLOWED", f"接口不支持 {method} 请求方法")
    raise AppError(404, "NOT_FOUND", "接口不存在")


# ---------------------------------------------------------------------------
# 静态资源辅助
# ---------------------------------------------------------------------------


def _guess_content_type(file_path: Path) -> str:
    """按扩展名返回确定的 MIME 类型（覆盖 html/css/js/svg/png/jpg/ico）。"""
    suffix = file_path.suffix.lower()
    if suffix in MIME_TYPES:
        return MIME_TYPES[suffix]
    guessed, _ = mimetypes.guess_type(file_path.name)
    return guessed or "application/octet-stream"


def _resolve_static_file(rel_path: str) -> Path | None:
    """把 /static/ 之后的相对路径安全映射为 app/static 内文件，防目录穿越。"""
    base = _static_dir().resolve()
    cleaned = rel_path.replace("\\", "/")
    parts = [part for part in cleaned.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        return None
    try:
        candidate = base.joinpath(*parts).resolve()
        candidate.relative_to(base)
        if not candidate.is_file():
            return None
    except (OSError, ValueError):
        return None
    return candidate


# ---------------------------------------------------------------------------
# HTTP 请求处理器
# ---------------------------------------------------------------------------


class CampusRelayRequestHandler(BaseHTTPRequestHandler):
    """单个 HTTP 请求的处理器：解析路由、鉴权、统一信封与静态文件。"""

    server_version = "CampusRelay/1.0"

    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        self._handle("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle("HEAD")

    def do_POST(self) -> None:  # noqa: N802
        self._handle("POST")

    def do_PUT(self) -> None:  # noqa: N802
        self._handle("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._handle("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        self._handle("DELETE")

    def log_message(self, fmt: str, *args: Any) -> None:
        """把默认 stderr 访问日志接入 logging，由 main() 统一配置级别。"""
        LOGGER.info("%s - %s", self.address_string(), fmt % args)

    # ---- 总入口与异常映射 ----

    def _handle(self, method: str) -> None:
        split = urllib.parse.urlsplit(self.path)
        raw_path = split.path or "/"
        query = urllib.parse.parse_qs(split.query, keep_blank_values=True)
        try:
            if raw_path == "/api" or raw_path.startswith("/api/"):
                self._handle_api(method, raw_path, query)
            else:
                self._handle_static(method, raw_path)
        except AppError as exc:
            self._safe_send_error(exc.status_code, exc.code, exc.message)
        except ConnectionError:
            LOGGER.debug("客户端提前断开连接：%s %s", method, raw_path)
        except (json.JSONDecodeError, UnicodeDecodeError, ValueError, TypeError) as exc:
            LOGGER.warning("请求参数格式/类型错误 %s %s：%s", method, raw_path, exc)
            self._safe_send_error(400, "INVALID_PARAMS", "请求参数格式或类型不正确")
        except Exception:
            LOGGER.exception("处理请求发生未预期异常：%s %s", method, raw_path)
            self._safe_send_error(500, "INTERNAL_ERROR", "服务器内部错误，请稍后重试")

    # ---- API 请求 ----

    def _handle_api(
        self,
        method: str,
        path: str,
        query: dict[str, list[str]],
    ) -> None:
        action, params = resolve_route(method, path)
        db_path: Path | str = self.server.db_path
        session_store: SessionStore = self.server.session_store

        # 每个请求独立打开 SQLite 连接，结束即关闭，绝不跨线程复用连接。
        conn = open_db(db_path)
        try:
            token = self.headers.get("X-Session-Token")
            user = None
            if not action.public:
                user = authenticate_request(token, conn, session_store)
            body = self._read_json_body() if method in _BODY_METHODS else {}
            ctx = RequestContext(
                conn=conn,
                user=user,
                body=body,
                query=query,
                params=params,
                db_path=db_path,
                session_store=session_store,
                token=token,
            )
            data = action.handler(ctx)
            self._send_json(action.status, {"ok": True, "data": data})
        finally:
            conn.close()

    def _read_json_body(self) -> dict:
        """读取并校验 JSON 请求体：空体视为 {}，非空必须是 JSON object。"""
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            if "chunked" in (self.headers.get("Transfer-Encoding") or "").lower():
                raise AppError(
                    400, "INVALID_PARAMS", "请求体必须提供 Content-Length（不支持分块传输）"
                )
            return {}
        try:
            length = int(raw_length)
        except (TypeError, ValueError):
            raise AppError(400, "INVALID_PARAMS", "Content-Length 非法")
        if length < 0:
            raise AppError(400, "INVALID_PARAMS", "Content-Length 非法")
        if length == 0:
            return {}
        if length > MAX_BODY_BYTES:
            raise AppError(400, "INVALID_PARAMS", "请求体过大")

        raw = self.rfile.read(length)
        if len(raw) != length:
            raise AppError(400, "INVALID_PARAMS", "请求体不完整")
        if not raw.strip():
            return {}
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise AppError(400, "INVALID_PARAMS", "请求体必须为 UTF-8 编码的 JSON")
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            raise AppError(400, "INVALID_PARAMS", "请求体必须为合法 JSON")
        if not isinstance(payload, dict):
            raise AppError(400, "INVALID_PARAMS", "请求体必须为 JSON 对象")
        return payload

    # ---- 响应输出 ----

    def _send_json(self, status: int, payload: Any) -> None:
        body = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _safe_send_error(self, status: int, code: str, message: str) -> None:
        """在连接可能已关闭时安全返回统一错误信封。"""
        try:
            self._send_json(
                status,
                {"ok": False, "error": {"code": code, "message": message}},
            )
        except OSError:
            LOGGER.debug("无法返回错误响应（客户端连接已关闭）")

    # ---- 静态资源（SPA）----

    def _handle_static(self, method: str, path: str) -> None:
        if method not in ("GET", "HEAD"):
            raise AppError(405, "METHOD_NOT_ALLOWED", "静态资源仅支持 GET/HEAD 请求")
        decoded = urllib.parse.unquote(path)
        if "\x00" in decoded:
            raise AppError(404, "NOT_FOUND", "资源不存在")

        index_file = _static_dir() / "index.html"

        if decoded == "/":
            if not index_file.is_file():
                raise AppError(404, "NOT_FOUND", "前端页面尚未部署（缺少 app/static/index.html）")
            self._send_static_file(index_file)
            return

        if decoded == "/static" or decoded.startswith("/static/"):
            rel_path = decoded[len("/static"):].lstrip("/")
            target = _resolve_static_file(rel_path)
            if target is None:
                raise AppError(404, "NOT_FOUND", "静态资源不存在")
            self._send_static_file(target)
            return

        # 其余非 /api 路径回退 SPA 入口（支持前端 History 路由）；入口缺失则 404。
        if not index_file.is_file():
            raise AppError(404, "NOT_FOUND", "资源不存在")
        self._send_static_file(index_file)

    def _send_static_file(self, file_path: Path) -> None:
        try:
            content = file_path.read_bytes()
        except OSError as exc:
            LOGGER.warning("读取静态资源失败 %s：%s", file_path, exc)
            raise AppError(404, "NOT_FOUND", "静态资源不存在")
        self.send_response(200)
        self.send_header("Content-Type", _guess_content_type(file_path))
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(content)


# ---------------------------------------------------------------------------
# 多线程服务器
# ---------------------------------------------------------------------------


class CampusRelayHTTPServer(ThreadingHTTPServer):
    """带共享会话表与数据库路径的多线程 HTTP 服务。"""

    daemon_threads = True
    allow_reuse_address = True
    # 20 线程并发抢单压测时允许更多同时建立的连接。
    request_queue_size = 128

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_class: type[BaseHTTPRequestHandler],
        db_path: Path | str,
        session_store: SessionStore,
    ) -> None:
        # 保留调用方传入的路径对象（Path 或 str），便于测试直接比对。
        self.db_path = db_path
        self.session_store = session_store
        super().__init__(server_address, handler_class)

    def server_bind(self) -> None:
        """绑定端口并设置地址复用；跳过 getfqdn 以免启动时等待 DNS 解析。"""
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)


def _seed_database_if_empty(db_file: Path | str, session_store: SessionStore) -> None:
    """users 表为空时灌入确定性演示剧本。"""
    conn = open_db(db_file)
    try:
        user_count = int(conn.execute("SELECT COUNT(*) FROM users").fetchone()[0])
    finally:
        conn.close()
    if user_count == 0:
        reset_demo_database(db_file, session_store)


def create_http_server(
    db_path: Path | str | None = None,
    host: str = "127.0.0.1",
    port: int = 0,
    auto_seed: bool = True,
) -> CampusRelayHTTPServer:
    """创建已初始化 schema 的 CampusRelay HTTP 服务（不自动 serve_forever）。

    - ``db_path`` 缺省为 ``config.DEFAULT_DB_PATH``；
    - ``auto_seed`` 为真且 users 表为空时自动调用 ``reset_demo_database``；
    - 返回的 server 实例带有 ``db_path`` 与 ``session_store`` 属性；
    - ``port=0`` 时由系统分配端口，测试可读取 ``server.server_address[1]``。
    """
    db_file = db_path if db_path is not None else config.DEFAULT_DB_PATH
    init_schema(db_file)
    session_store = SessionStore()
    if auto_seed:
        _seed_database_if_empty(db_file, session_store)
    server = CampusRelayHTTPServer(
        (host, port),
        CampusRelayRequestHandler,
        db_path=db_file,
        session_store=session_store,
    )
    return server


# ---------------------------------------------------------------------------
# 启动入口
# ---------------------------------------------------------------------------


def _build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.server",
        description="校顺达（CampusRelay）本地 HTTP 服务",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get("CAMPUS_RELAY_HOST") or config.DEFAULT_HOST,
        help="监听地址，也可用环境变量 CAMPUS_RELAY_HOST 配置（默认 127.0.0.1）",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=os.environ.get("CAMPUS_RELAY_PORT") or str(config.DEFAULT_PORT),
        help="监听端口，也可用环境变量 CAMPUS_RELAY_PORT 配置（默认 8000；0 表示自动分配）",
    )
    parser.add_argument(
        "--db",
        default=os.environ.get("CAMPUS_RELAY_DB") or None,
        help="SQLite 数据库路径，也可用环境变量 CAMPUS_RELAY_DB 配置（默认 app/data/campus_relay.db）",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """命令行启动：初始化/灌入演示库、打印访问地址并 serve_forever。"""
    args = _build_arg_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    try:
        server = create_http_server(
            db_path=args.db,
            host=args.host,
            port=args.port,
            auto_seed=True,
        )
    except OSError as exc:
        print(f"[CampusRelay] 启动失败：{exc}", file=sys.stderr)
        return 1

    bound_host, bound_port = server.server_address[0], server.server_address[1]
    display_host = "127.0.0.1" if str(bound_host) in ("0.0.0.0", "::") else str(bound_host)
    print(f"[CampusRelay] 校顺达服务已启动：http://{display_host}:{bound_port}")
    print(f"[CampusRelay] 数据库文件：{server.db_path}")
    print("[CampusRelay] 按 Ctrl+C 停止服务")
    sys.stdout.flush()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[CampusRelay] 收到中断信号，正在关闭服务...")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
