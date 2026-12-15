"""HTTP API 契约回归测试：参数类型/错误 JSON/404/敏感字段/201/统一错误信封。

依据 design/03 与 design/05 的字段级契约，覆盖：
- null/类型非法参数（register/login/preferences/quote/orders/verify 等）统一 400；
- 非法 JSON、数组/标量/非 object 请求体统一 400；
- 未知 API 路径与不存在资源 404；
- 响应与列表不泄露 password_hash / 明文取件码 / 核验码等敏感字段；
- 注册/申请/订单/纠纷/评价 201 Created；
- 401/403 统一错误信封。
"""

from __future__ import annotations

from typing import Any

from app.config import DEMO_PASSWORD
from app.tests.http_helpers import HttpTestCase

ORDER_BODY_DEFAULTS: dict[str, Any] = {
    "pickup_loc_id": 1,
    "drop_loc_id": 5,
    "package_size": "SMALL",
    "is_peak": False,
    "urgent_tip": 0.0,
    "pickup_code": "C-001-01",
    "note": "契约测试订单",
    "deadline_minutes": 60,
}

# 列表项（OrderSummary）按 design/05 2.5 永不包含的敏感字段。
FORBIDDEN_SUMMARY_KEYS = {
    "pickup_code",
    "verify_code",
    "pricing_snapshot",
    "pricing_snapshot_json",
    "note",
}


def order_payload(**overrides: Any) -> dict:
    body = dict(ORDER_BODY_DEFAULTS)
    body.update(overrides)
    return body


def collect_keys(value: Any) -> set[str]:
    """递归收集 JSON 载荷中的全部对象键，用于全局敏感键扫描。"""
    keys: set[str] = set()
    if isinstance(value, dict):
        for key, child in value.items():
            keys.add(str(key))
            keys.update(collect_keys(child))
    elif isinstance(value, list):
        for child in value:
            keys.update(collect_keys(child))
    return keys


class ApiContractParamsTest(HttpTestCase):
    """参数类型与请求体格式契约。"""

    def test_null_and_type_errors_return_400(self) -> None:
        # ---- 注册：student_no / name / password 为 null 或类型错误均 400，不得被 str(None) 绕过 ----
        register_invalid = [
            {"student_no": None, "name": "合法姓名", "password": "Passw0rd!"},
            {"student_no": "20260011", "name": None, "password": "Passw0rd!"},
            {"student_no": "20260011", "name": "合法姓名", "password": None},
            {"student_no": 20260011, "name": "合法姓名", "password": "Passw0rd!"},
            {"student_no": "20260011", "name": ["张"], "password": "Passw0rd!"},
            {"student_no": "20260011", "name": "合法姓名", "password": 12345678},
            {},
            {"student_no": "20260011", "name": "合法姓名", "password": "123"},  # 密码不足 4 位
            {"student_no": "   ", "name": "合法姓名", "password": "Passw0rd!"},
            {"student_no": "20260011", "name": "   ", "password": "Passw0rd!"},
        ]
        for body in register_invalid:
            self.request(
                "POST",
                "/api/auth/register",
                body=body,
                expect_status=400,
                expect_error="INVALID_PARAMS",
            )
        self.assertIsNone(
            self.fetch_one("SELECT id FROM users WHERE student_no = '20260011'"),
            "非法注册请求不应写入用户",
        )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM users")), 8)

        # ---- 登录：字段为 null / 非字符串 / 空 → 400；错误凭据才是 401 ----
        login_invalid = [
            {"student_no": None, "password": DEMO_PASSWORD},
            {"student_no": "stu_zhang", "password": None},
            {"student_no": 12345, "password": DEMO_PASSWORD},
            {"student_no": "stu_zhang", "password": 12345678},
            {},
            {"student_no": "", "password": ""},
            {"student_no": "   ", "password": DEMO_PASSWORD},
        ]
        for body in login_invalid:
            self.request(
                "POST",
                "/api/auth/login",
                body=body,
                expect_status=400,
                expect_error="INVALID_PARAMS",
            )
        self.request(
            "POST",
            "/api/auth/login",
            body={"student_no": "stu_zhang", "password": "WrongPassword"},
            expect_status=401,
            expect_error="UNAUTHORIZED",
        )

        # ---- 偏好更新：点位 ID 必须为整数或 null；1.5 / true / "1" 等一律 400 ----
        stu_token = self.demo_switch("stu_zhang")
        for field in ("preferred_pickup_id", "preferred_drop_id"):
            for bad_value in (1.5, True, "1", [1], {"id": 1}, 1.0):
                self.request(
                    "PUT",
                    "/api/users/me/preferences",
                    token=stu_token,
                    body={field: bad_value},
                    expect_status=400,
                    expect_error="INVALID_PARAMS",
                )
        row = self.db_user("stu_zhang")
        self.assertIsNone(row["preferred_pickup_id"], "非法偏好更新不应落库")
        self.assertIsNone(row["preferred_drop_id"], "非法偏好更新不应落库")

        # 不存在的点位 404；合法整数更新 200。
        self.request(
            "PUT",
            "/api/users/me/preferences",
            token=stu_token,
            body={"preferred_pickup_id": 999},
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        updated = self.request(
            "PUT",
            "/api/users/me/preferences",
            token=stu_token,
            body={"preferred_pickup_id": 1},
            expect_status=200,
        ).data
        self.assertEqual(updated["preferred_pickup_id"], 1)
        self.assertIsNone(updated["preferred_drop_id"])

        # ---- 计价试算与下单：null/越界/非法枚举/精度错误 → 400 ----
        quote_invalid = [
            {"pickup_loc_id": None, "drop_loc_id": 5, "package_size": "SMALL"},
            {"pickup_loc_id": 1, "drop_loc_id": None, "package_size": "SMALL"},
            {"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": None},
            {"pickup_loc_id": 1, "drop_loc_id": 1, "package_size": "SMALL"},
            {"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "HUGE"},
            {"pickup_loc_id": True, "drop_loc_id": 5, "package_size": "SMALL"},
            {"pickup_loc_id": "abc", "drop_loc_id": 5, "package_size": "SMALL"},
            {"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "SMALL", "urgent_tip": -1},
            {"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "SMALL", "urgent_tip": 1.234},
            {"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "SMALL", "urgent_tip": True},
            {"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "SMALL", "is_peak": "maybe"},
        ]
        for body in quote_invalid:
            self.request(
                "POST",
                "/api/pricing/quote",
                token=stu_token,
                body=body,
                expect_status=400,
                expect_error="INVALID_PARAMS",
            )
        base_quote = {"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "SMALL"}
        self.request(
            "POST",
            "/api/pricing/quote",
            token=stu_token,
            body=base_quote,
            expect_status=200,
        )
        # 点位不存在 404。
        self.request(
            "POST",
            "/api/pricing/quote",
            token=stu_token,
            body={"pickup_loc_id": 999, "drop_loc_id": 5, "package_size": "SMALL"},
            expect_status=404,
            expect_error="NOT_FOUND",
        )

        order_invalid = [
            {"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "SMALL"},  # 缺 pickup_code
            order_payload(pickup_code=None),
            order_payload(pickup_code=12345),
            order_payload(pickup_code=""),
            order_payload(package_size=None),
            order_payload(drop_loc_id=None),
            order_payload(deadline_minutes=1),
            order_payload(deadline_minutes=1441),
            order_payload(deadline_minutes=1.5),
            order_payload(deadline_at="2020-01-01 00:00:00"),
            order_payload(deadline_at="not-a-datetime"),
            order_payload(urgent_tip=-0.01),
            order_payload(note=123),
        ]
        for body in order_invalid:
            self.request(
                "POST",
                "/api/orders",
                token=stu_token,
                body=body,
                expect_status=400,
                expect_error="INVALID_PARAMS",
            )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM orders")), 16, "非法下单不得写入订单")

        # ---- 核验码缺失/非字符串 → 400；纠纷非法参数 → 400 ----
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=stu_token,
            body={},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=stu_token,
            body={"verify_code": None},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=stu_token,
            body={"verify_code": 6194},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )
        for body in (
            {"order_id": None, "reason_type": "DAMAGED", "evidence_text": "有效举证说明"},
            {"order_id": 7, "reason_type": None, "evidence_text": "有效举证说明"},
            {"order_id": 7, "reason_type": "DAMAGED", "evidence_text": None},
            {"order_id": 7, "reason_type": "UNKNOWN", "evidence_text": "有效举证说明"},
            {"order_id": 7, "reason_type": "DAMAGED", "evidence_text": "   "},
        ):
            self.request(
                "POST",
                "/api/disputes",
                token=stu_token,
                body=body,
                expect_status=400,
                expect_error="INVALID_PARAMS",
            )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM disputes")), 1)
        self.assertEqual(self.db_order(7)["status"], "DELIVERED")

    def test_malformed_json_body_returns_400(self) -> None:
        # 非法 JSON 文本 / 非 object JSON / 非法 UTF-8 字节统一 400 INVALID_PARAMS。
        malformed_texts = [
            "{",
            "not-json",
            '{"student_no": "stu_zhang",}',
            "[1, 2, 3]",
            "[]",
            '"just-a-string"',
            "12345",
            "null",
            "true",
            "{} trailing",
        ]
        for raw in malformed_texts:
            response = self.raw_request(
                "POST", "/api/auth/login", raw_body=raw
            )
            self.assert_error(response, 400, "INVALID_PARAMS")
            self.assert_api_envelope(response, "POST", "/api/auth/login")

        response = self.raw_request(
            "POST", "/api/auth/login", raw_body=b"\xff\xfe\xfd"
        )
        self.assert_error(response, 400, "INVALID_PARAMS")
        self.assert_api_envelope(response, "POST", "/api/auth/login")

        # 已认证接口：通过鉴权后解析请求体，非法 JSON / 非 object 体仍为 400 统一信封。
        stu_token = self.demo_switch("stu_zhang")
        for method, path in (
            ("POST", "/api/orders"),
            ("POST", "/api/pricing/quote"),
            ("PUT", "/api/users/me/preferences"),
            ("PUT", "/api/pricing/rules"),
        ):
            response = self.raw_request(method, path, token=stu_token, raw_body="[1, 2]")
            self.assert_error(response, 400, "INVALID_PARAMS")
            self.assert_api_envelope(response, method, path)
        # 合法 JSON 但字段类型非法（size_fees 必须为对象）→ 400。
        admin_token = self.demo_switch("admin01")
        response = self.raw_request(
            "PUT", "/api/pricing/rules", token=admin_token, raw_body='{"size_fees": 1}'
        )
        self.assert_error(response, 400, "INVALID_PARAMS")
        self.assert_api_envelope(response, "PUT", "/api/pricing/rules")


class ApiContractEnvelopeTest(HttpTestCase):
    """错误信封、404、敏感字段、201 与 401/403 契约。"""

    def test_unknown_paths_and_missing_resources_return_404(self) -> None:
        # 未知 API 路径 404 NOT_FOUND，且仍为统一 JSON 错误信封。
        for method, path in (
            ("GET", "/api/unknown"),
            ("GET", "/api/unknown/path"),
            ("POST", "/api/unknown"),
            ("GET", "/api/orders/abc"),
            ("GET", "/api/orders/1/unknown"),
        ):
            response = self.raw_request(method, path, body={} if method == "POST" else None)
            self.assert_error(response, 404, "NOT_FOUND")
            self.assert_api_envelope(response, method, path)

        # 不存在的订单 / 申请 / 纠纷 / 账号 404。
        stu_token = self.demo_switch("stu_zhang")
        admin_token = self.demo_switch("admin01")
        runner_token = self.demo_switch("run_watch")
        self.request(
            "GET", "/api/orders/999999", token=stu_token, expect_status=404, expect_error="NOT_FOUND"
        )
        self.request(
            "POST",
            "/api/orders/999999/grab",
            token=self.demo_switch("run_top"),
            body={},
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.request(
            "POST",
            "/api/orders/999999/delay",
            token=runner_token,
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.request(
            "POST",
            "/api/admin/runner-applications/999999/review",
            token=admin_token,
            body={"decision": "APPROVED"},
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.request(
            "POST",
            "/api/disputes/999999/reply",
            token=runner_token,
            body={"runner_reply": "回复"},
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.request(
            "POST",
            "/api/admin/disputes/999999/resolve",
            token=admin_token,
            body={"decision": "REJECT_CLAIM"},
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.request(
            "POST",
            "/api/auth/demo-switch",
            body={"student_no": "no_such_demo"},
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.request(
            "PUT",
            "/api/users/me/preferences",
            token=stu_token,
            body={"preferred_drop_id": 999},
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        self.request(
            "POST",
            "/api/disputes",
            token=stu_token,
            body={
                "order_id": 999999,
                "reason_type": "DAMAGED",
                "evidence_text": "有效举证说明文字",
            },
            expect_status=404,
            expect_error="NOT_FOUND",
        )

    def test_sensitive_fields_not_leaked(self) -> None:
        admin_token = self.demo_switch("admin01")
        stu_token = self.demo_switch("stu_zhang")
        runner_token = self.demo_switch("run_top")
        other_user_token = self.demo_switch("stu_li")

        # ---- 认证相关响应绝不出现 password_hash 或哈希前缀 ----
        register_resp = self.request(
            "POST",
            "/api/auth/register",
            body={"student_no": "20260010", "name": "契约同学", "password": "Passw0rd!"},
            expect_status=201,
        )
        login_resp = self.request(
            "POST",
            "/api/auth/login",
            body={"student_no": "20260010", "password": "Passw0rd!"},
            expect_status=200,
        )
        me_resp = self.request(
            "GET", "/api/auth/me", token=register_resp.data["token"], expect_status=200
        )
        accounts_resp = self.request(
            "GET", "/api/auth/demo-accounts", expect_status=200
        )
        for label, resp in (
            ("register", register_resp),
            ("login", login_resp),
            ("me", me_resp),
            ("demo-accounts", accounts_resp),
        ):
            self.assertNotIn("password_hash", resp.text, f"{label} 响应泄露 password_hash")
            self.assertNotIn("pbkdf2_sha256$", resp.text, f"{label} 响应泄露口令哈希")
            self.assertNotIn("password_hash", collect_keys(resp.payload), f"{label} 响应包含 password_hash 键")

        # ---- 订单列表：不含明文取件码/核验码/计价快照/备注 ----
        lobby_resp = self.request(
            "GET", "/api/orders/lobby", token=runner_token, expect_status=200
        )
        lobby = lobby_resp.data
        self.assertEqual(len(lobby), 4)
        for item in lobby:
            self.assertTrue(item.keys().isdisjoint(FORBIDDEN_SUMMARY_KEYS), f"大厅列表含敏感字段：{sorted(item.keys() & FORBIDDEN_SUMMARY_KEYS)}")
        for secret in ("3-102-89", "1-405-12", "7-208-64", "4-119-53", "2468", "3579", "1357", "8642"):
            self.assertNotIn(secret, lobby_resp.text, f"大厅响应泄露敏感码 {secret}")

        mine_resp = self.request(
            "GET", "/api/orders/mine", token=stu_token, expect_status=200
        )
        mine = mine_resp.data
        self.assertTrue(mine)
        for item in mine:
            self.assertTrue(item.keys().isdisjoint(FORBIDDEN_SUMMARY_KEYS), f"/orders/mine 含敏感字段：{sorted(item.keys() & FORBIDDEN_SUMMARY_KEYS)}")
        for secret in ("3-102-89", "5-204-77", "2-308-41", "2468", "6194", "4829"):
            self.assertNotIn(secret, mine_resp.text, f"/orders/mine 响应泄露敏感码 {secret}")

        runner_orders_resp = self.request(
            "GET", "/api/orders/runner", token=runner_token, expect_status=200
        )
        runner_orders = runner_orders_resp.data
        self.assertTrue(runner_orders)
        for item in runner_orders:
            self.assertTrue(item.keys().isdisjoint(FORBIDDEN_SUMMARY_KEYS), f"/orders/runner 含敏感字段：{sorted(item.keys() & FORBIDDEN_SUMMARY_KEYS)}")
        for secret in ("2-308-41", "6194", "1-101-11", "1111", "3-505-55", "5555"):
            self.assertNotIn(secret, runner_orders_resp.text, f"/orders/runner 响应泄露敏感码 {secret}")

        # ---- 订单详情脱敏：无关用户拿不到取件码/核验码；管理员无核验码；发单人可见核验码 ----
        unrelated_detail = self.get_order(other_user_token, 7)
        self.assertIsNone(unrelated_detail["pickup_code"])
        self.assertIsNone(unrelated_detail["verify_code"])
        admin_detail = self.get_order(admin_token, 7)
        self.assertEqual(admin_detail["pickup_code"], "2-308-41")
        self.assertIsNone(admin_detail["verify_code"])
        creator_detail = self.get_order(stu_token, 7)
        self.assertEqual(creator_detail["pickup_code"], "2-308-41")
        self.assertEqual(creator_detail["verify_code"], "6194")

        # ---- 纠纷、信用审计、骑手申请、看板、偏好响应均不含 password_hash / 口令哈希 ----
        dispute_list = self.request(
            "GET", "/api/disputes", token=admin_token, expect_status=200
        )
        credit_logs = self.request(
            "GET", "/api/users/me/credit-logs", token=runner_token, expect_status=200
        )
        applications = self.request(
            "GET", "/api/admin/runner-applications", token=admin_token, expect_status=200
        )
        dashboard = self.request(
            "GET", "/api/dashboard/overview", token=admin_token, expect_status=200
        )
        preferences = self.request(
            "PUT",
            "/api/users/me/preferences",
            token=stu_token,
            body={"preferred_drop_id": 5},
            expect_status=200,
        )
        for label, resp in (
            ("disputes", dispute_list),
            ("credit-logs", credit_logs),
            ("runner-applications", applications),
            ("dashboard", dashboard),
            ("preferences", preferences),
        ):
            self.assertNotIn("password_hash", resp.text, f"{label} 响应泄露 password_hash")
            self.assertNotIn("pbkdf2_sha256$", resp.text, f"{label} 响应泄露口令哈希")
        # 骑手申请仅返回脱敏证件号与必要字段。
        for application in applications.data:
            self.assertNotIn("password_hash", application)
            self.assertNotIn("id_card", application)
            self.assertIn("id_card_masked", application)
            self.assertIn("*", application["id_card_masked"])

    def test_created_resources_return_201(self) -> None:
        admin_token = self.demo_switch("admin01")
        admin_id = int(self.db_user("admin01")["id"])
        stu_token = self.demo_switch("stu_zhang")
        run_norm_token = self.demo_switch("run_norm")
        run_norm_id = int(self.db_user("run_norm")["id"])

        # 1) 注册 201。
        register_resp = self.request(
            "POST",
            "/api/auth/register",
            body={"student_no": "20260003", "name": "契约注册", "password": "Passw0rd!"},
            expect_status=201,
        )
        self.assertEqual(register_resp.status, 201)
        self.assertIs(register_resp.ok, True)
        user_token = register_resp.data["token"]
        self.assertEqual(register_resp.data["user"]["student_no"], "20260003")

        # 2) 骑手申请 201。
        apply_resp = self.request(
            "POST",
            "/api/runner/applications",
            token=user_token,
            body={
                "real_name": "契约注册",
                "id_card_masked": "3201********4455",
                "apply_note": "申请成为校园骑手",
            },
            expect_status=201,
        )
        self.assertEqual(apply_resp.status, 201)
        self.assertEqual(apply_resp.data["status"], "PENDING")
        self.assertEqual(apply_resp.data["runner_status"], "PENDING")
        self.assertIs(apply_resp.ok, True)

        # 3) 创建订单 201（返回 OrderDetail，含生成核验码与冻结快照）。
        order_resp = self.request(
            "POST",
            "/api/orders",
            token=stu_token,
            body=order_payload(
                pickup_loc_id=1, drop_loc_id=5, package_size="SMALL", urgent_tip=0.0, pickup_code="C-201-01"
            ),
            expect_status=201,
        )
        self.assertEqual(order_resp.status, 201)
        self.assertIs(order_resp.ok, True)
        created_order = order_resp.data
        self.assertEqual(created_order["status"], "PENDING")
        self.assertEqual(created_order["creator"]["student_no"], "stu_zhang")
        self.assertEqual(created_order["pickup_code_masked"], "C-****-01")
        self.assertIsNone(created_order["pickup_code"])  # PENDING 不下发明文
        self.assertRegex(created_order["verify_code"], r"^\d{4}$")
        self.assertTrue(1000 <= int(created_order["verify_code"]) <= 9999)
        self.assertEqual(created_order["pricing_snapshot"]["base_fee"], 2.0)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM orders")), 17)

        # 余额不足 → 400 INSUFFICIENT_BALANCE，不写入订单。
        poor = self.register("20260004", "余额不足同学")
        insufficient = self.request(
            "POST",
            "/api/orders",
            token=poor["token"],
            body=order_payload(urgent_tip=150.0, pickup_code="C-201-02"),
            expect_status=400,
            expect_error="INSUFFICIENT_BALANCE",
        )
        self.assertEqual(insufficient.status, 400)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM orders")), 17)

        # 4) 发起纠纷 201（对 seed 订单 7 DELIVERED）。
        dispute_resp = self.request(
            "POST",
            "/api/disputes",
            token=stu_token,
            body={
                "order_id": 7,
                "reason_type": "DAMAGED",
                "evidence_text": "外包装破损严重，内件物品出现明显损坏，申请平台核查并赔付。",
            },
            expect_status=201,
        )
        self.assertEqual(dispute_resp.status, 201)
        self.assertIs(dispute_resp.ok, True)
        dispute = dispute_resp.data
        self.assertEqual(dispute["order_id"], 7)
        self.assertEqual(dispute["status"], "OPEN")
        self.assertEqual(dispute["order_status"], "DISPUTED")
        self.assertEqual(dispute["claimant_id"], int(self.db_user("stu_zhang")["id"]))
        self.assertEqual(dispute["low_credit_claimant"], False)
        self.assertEqual(self.db_order(7)["status"], "DISPUTED")
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM disputes")), 2)
        # 同一订单重复发起 409 DISPUTE_EXISTS。
        self.request(
            "POST",
            "/api/disputes",
            token=stu_token,
            body={
                "order_id": 7,
                "reason_type": "DAMAGED",
                "evidence_text": "重复发起纠纷的举证说明文字内容。",
            },
            expect_status=409,
            expect_error="DISPUTE_EXISTS",
        )

        # 5) 评价 201：新建订单走完履约闭环后由发单人评价。
        flow_order = self.request(
            "POST",
            "/api/orders",
            token=stu_token,
            body=order_payload(
                pickup_loc_id=1, drop_loc_id=5, package_size="SMALL", urgent_tip=0.0, pickup_code="C-201-03"
            ),
            expect_status=201,
        ).data
        flow_order_id = flow_order["id"]
        flow_verify_code = flow_order["verify_code"]
        self.request(
            "POST",
            f"/api/orders/{flow_order_id}/grab",
            token=run_norm_token,
            body={},
            expect_status=200,
        )
        self.request(
            "POST",
            f"/api/orders/{flow_order_id}/pickup",
            token=run_norm_token,
            body={"pickup_proof": "取件凭证 C-201-03"},
            expect_status=200,
        )
        self.request(
            "POST",
            f"/api/orders/{flow_order_id}/deliver",
            token=run_norm_token,
            expect_status=200,
        )
        verified = self.request(
            "POST",
            f"/api/orders/{flow_order_id}/verify",
            token=stu_token,
            body={"verify_code": flow_verify_code},
            expect_status=200,
        ).data
        self.assertEqual(verified["status"], "COMPLETED")
        review_resp = self.request(
            "POST",
            f"/api/orders/{flow_order_id}/review",
            token=stu_token,
            body={"rating": 5, "comment": "非常顺利，感谢！"},
            expect_status=201,
        )
        self.assertEqual(review_resp.status, 201)
        self.assertIs(review_resp.ok, True)
        review_data = review_resp.data
        self.assertEqual(review_data["order"]["status"], "COMPLETED")
        review = review_data["review"]
        self.assertEqual(review["order_id"], flow_order_id)
        self.assertEqual(review["reviewer_id"], int(self.db_user("stu_zhang")["id"]))
        self.assertEqual(review["target_user_id"], run_norm_id)
        self.assertEqual(review["rating"], 5)
        self.assertEqual(review["comment"], "非常顺利，感谢！")
        self.assertEqual(review["credit_delta"], 1)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM reviews")), 8)

    def test_unauthorized_and_forbidden_envelopes(self) -> None:
        # 全部受保护接口：无 Token → 401 UNAUTHORIZED 统一错误信封。
        protected = [
            ("GET", "/api/auth/me"),
            ("POST", "/api/auth/logout"),
            ("GET", "/api/runner/applications/mine"),
            ("POST", "/api/runner/applications"),
            ("GET", "/api/admin/runner-applications"),
            ("POST", "/api/admin/runner-applications/5/review"),
            ("GET", "/api/users/me/credit-logs"),
            ("PUT", "/api/users/me/preferences"),
            ("POST", "/api/pricing/quote"),
            ("PUT", "/api/pricing/rules"),
            ("POST", "/api/orders"),
            ("GET", "/api/orders/mine"),
            ("GET", "/api/orders/lobby"),
            ("GET", "/api/orders/runner"),
            ("GET", "/api/orders/1"),
            ("POST", "/api/orders/1/grab"),
            ("POST", "/api/orders/1/abandon"),
            ("POST", "/api/orders/1/cancel"),
            ("POST", "/api/orders/1/pickup"),
            ("POST", "/api/orders/1/deliver"),
            ("POST", "/api/orders/1/verify"),
            ("POST", "/api/orders/1/review"),
            ("POST", "/api/orders/1/delay"),
            ("POST", "/api/disputes"),
            ("GET", "/api/disputes"),
            ("POST", "/api/disputes/1/reply"),
            ("POST", "/api/admin/disputes/1/resolve"),
            ("GET", "/api/dashboard/overview"),
        ]
        for method, path in protected:
            body = {} if method in ("POST", "PUT") else None
            response = self.raw_request(method, path, body=body)
            self.assert_error(response, 401, "UNAUTHORIZED")
            self.assert_api_envelope(response, method, path)
            # 无效 Token 同样 401。
            response = self.raw_request(method, path, token="bogus-token", body=body)
            self.assert_error(response, 401, "UNAUTHORIZED")
            self.assert_api_envelope(response, method, path)

        # 公开接口无 Token 仍可访问。
        self.request("GET", "/api/locations", expect_status=200)
        self.request("GET", "/api/pricing/rules", expect_status=200)
        self.request("GET", "/api/auth/demo-accounts", expect_status=200)

        # 403 统一错误信封：普通用户访问管理员接口 / 骑手接口。
        stu_token = self.demo_switch("stu_zhang")
        admin_token = self.demo_switch("admin01")
        run_top_token = self.demo_switch("run_top")
        forbidden_cases = [
            (stu_token, "GET", "/api/admin/runner-applications", None, "FORBIDDEN"),
            (stu_token, "POST", "/api/admin/runner-applications/5/review", {"decision": "APPROVED"}, "FORBIDDEN"),
            (stu_token, "PUT", "/api/pricing/rules", {"base_fee": 3.0}, "FORBIDDEN"),
            (stu_token, "POST", "/api/admin/disputes/1/resolve", {"decision": "REJECT_CLAIM"}, "FORBIDDEN"),
            (stu_token, "GET", "/api/orders/lobby", None, "RUNNER_NOT_APPROVED"),
            (stu_token, "GET", "/api/orders/runner", None, "RUNNER_NOT_APPROVED"),
            (stu_token, "POST", "/api/orders/1/grab", {}, "RUNNER_NOT_APPROVED"),
            (stu_token, "POST", "/api/orders/1/pickup", {"pickup_proof": "x"}, "RUNNER_NOT_APPROVED"),
            (stu_token, "POST", "/api/orders/1/deliver", {}, "RUNNER_NOT_APPROVED"),
            (stu_token, "POST", "/api/orders/1/delay", {}, "RUNNER_NOT_APPROVED"),
            (admin_token, "POST", "/api/orders", order_payload(), "FORBIDDEN"),
            (admin_token, "POST", "/api/orders/1/cancel", {}, "FORBIDDEN"),
            (admin_token, "POST", "/api/runner/applications", {"real_name": "管理员", "id_card_masked": "3201********0000"}, "FORBIDDEN"),
            (run_top_token, "GET", "/api/admin/runner-applications", None, "FORBIDDEN"),
            (run_top_token, "POST", "/api/admin/disputes/1/resolve", {"decision": "REJECT_CLAIM"}, "FORBIDDEN"),
        ]
        for token, method, path, body, expected_code in forbidden_cases:
            response = self.raw_request(method, path, token=token, body=body)
            self.assert_error(response, 403, expected_code)
            self.assert_api_envelope(response, method, path)

        # 资源级 403：非发单人取消/发起纠纷；非相关方核验；非发单人评价；非中标骑手弃单。
        other_token = self.demo_switch("stu_li")
        admin_forbidden = [
            (other_token, "POST", "/api/orders/1/cancel", None, "FORBIDDEN"),
            (other_token, "POST", "/api/orders/5/abandon", None, "RUNNER_NOT_APPROVED"),
            (other_token, "POST", "/api/disputes", {"order_id": 5, "reason_type": "DAMAGED", "evidence_text": "有效举证说明"}, "FORBIDDEN"),
            (other_token, "POST", "/api/orders/7/verify", {"verify_code": "6194"}, "FORBIDDEN"),
            (run_top_token, "POST", "/api/orders/7/review", {"rating": 5}, "FORBIDDEN"),
            (run_top_token, "POST", "/api/orders/6/delay", None, "FORBIDDEN"),
            (run_top_token, "POST", "/api/disputes/1/reply", {"runner_reply": "不是我配送的"}, "FORBIDDEN"),
            (other_token, "POST", "/api/disputes/1/reply", {"runner_reply": "发单人不能回复"}, "RUNNER_NOT_APPROVED"),
            (admin_token, "POST", "/api/orders/1/grab", {}, "RUNNER_NOT_APPROVED"),
            (admin_token, "GET", "/api/orders/lobby", None, "RUNNER_NOT_APPROVED"),
        ]
        for token, method, path, body, expected_code in admin_forbidden:
            response = self.raw_request(method, path, token=token, body=body)
            self.assert_error(response, 403, expected_code)
            self.assert_api_envelope(response, method, path)
            self.assertEqual(set(response.payload.keys()), {"ok", "error"})
            self.assertEqual(set(response.error.keys()) >= {"code", "message"}, True)


__all__ = [
    "ApiContractParamsTest",
    "ApiContractEnvelopeTest",
]
