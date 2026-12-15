"""HTTP 级验收测试 TC-01～TC-09（design/04 第二节 + design/05 字段级契约）。

全部用例通过 ``app.server.create_http_server`` 在临时 SQLite 库 + 后台线程真实
HTTP 服务上运行，覆盖：
- TC-01 双轨认证与 RBAC；
- TC-02 骑手实名申请审核流转；
- TC-03 四档信用边界与低信用发单/举证；
- TC-04 计价快照隔离；
- TC-05 顺路评分可解释性与脱敏；
- TC-06 20 线程并发抢单；
- TC-07 取件码脱敏与终态销毁；
- TC-08 核验错误码与防重复结算；
- TC-09 禁抢自单、状态守卫与重复评价。
"""

from __future__ import annotations

import json
import threading
from typing import Any

from app.auth import hash_password
from app.config import now_str
from app.db import immediate_tx
from app.tests.http_helpers import (
    DEMO_ACCOUNTS,
    HttpResponse,
    HttpTestCase,
)

# 复用 http_helpers 的登录/演示切换/请求断言辅助；各 TC 一个或多个 test 方法。
ORDER_BODY_DEFAULTS: dict[str, Any] = {
    "pickup_loc_id": 1,
    "drop_loc_id": 5,
    "package_size": "SMALL",
    "is_peak": False,
    "urgent_tip": 0.0,
    "pickup_code": "1-234-56",
    "note": "HTTP 测试订单",
    "deadline_minutes": 60,
}


def order_payload(**overrides: Any) -> dict:
    """构造合法的 create_order 请求体，并允许按用例覆盖字段。"""
    body = dict(ORDER_BODY_DEFAULTS)
    body.update(overrides)
    return body


def snapshot_of(order: dict) -> dict:
    """读取订单详情中的计价快照。"""
    snapshot = order.get("pricing_snapshot")
    assert isinstance(snapshot, dict), f"pricing_snapshot 应为对象：{order!r}"
    return snapshot


class Tc01AuthRbacTest(HttpTestCase):
    """TC-01 双轨认证与越权隔离。"""

    def test_tc01_register_login_me_logout(self) -> None:
        # 演示账号列表公开可读，8 个账号且不含 password_hash。
        accounts_resp = self.request(
            "GET", "/api/auth/demo-accounts", expect_status=200
        )
        accounts = accounts_resp.data
        self.assertIsInstance(accounts, list)
        self.assertEqual(len(accounts), 8)
        self.assertEqual([u["student_no"] for u in accounts], list(DEMO_ACCOUNTS))
        self.assertNotIn("password_hash", accounts_resp.text)
        for account in accounts:
            self.assertNotIn("password_hash", account)
            self.assertTrue(account["is_demo"])
            self.assertIn("credit_tier", account)
            self.assertIn("max_active_orders", account)
            self.assertIn("is_high_credit", account)

        # 正常注册：201 + 初始信用 85 + 余额 100，签发 Token。
        register_resp = self.request(
            "POST",
            "/api/auth/register",
            body={
                "student_no": "20261234",
                "name": "测试同学",
                "password": "Secur3!pass",
            },
            expect_status=201,
        )
        self.assertNotIn("password_hash", register_resp.text)
        data = register_resp.data
        self.assertIsInstance(data["token"], str)
        self.assertTrue(data["token"])
        user = data["user"]
        self.assertEqual(user["student_no"], "20261234")
        self.assertEqual(user["name"], "测试同学")
        self.assertEqual(user["role"], "user")
        self.assertEqual(user["runner_status"], "NONE")
        self.assertEqual(user["credit_score"], 85)
        self.assertEqual(user["credit_tier"], "正常骑手")
        self.assertEqual(user["max_active_orders"], 2)
        self.assertIs(user["is_high_credit"], False)
        self.assertEqual(user["balance"], 100.0)
        self.assertIs(user["is_demo"], False)
        self.assertEqual(user["active_runner_orders"], 0)
        self.assertEqual(user["active_creator_orders"], 0)
        self.assertNotIn("password_hash", user)

        # 口令以 PBKDF2 哈希落库，绝不存明文。
        row = self.db_user("20261234")
        self.assertNotEqual(row["password_hash"], "Secur3!pass")
        self.assertTrue(row["password_hash"].startswith("pbkdf2_sha256$"))
        self.assertNotIn("Secur3!pass", row["password_hash"])

        # 重复注册 409 DUPLICATE_STUDENT_NO。
        self.request(
            "POST",
            "/api/auth/register",
            body={
                "student_no": "20261234",
                "name": "重复同学",
                "password": "Other!pass",
            },
            expect_status=409,
            expect_error="DUPLICATE_STUDENT_NO",
        )

        # 正常登录成功。
        login_resp = self.request(
            "POST",
            "/api/auth/login",
            body={"student_no": "20261234", "password": "Secur3!pass"},
            expect_status=200,
        )
        self.assertNotIn("password_hash", login_resp.text)
        login_data = login_resp.data
        self.assertTrue(login_data["token"])
        self.assertEqual(login_data["user"]["student_no"], "20261234")
        token = login_data["token"]

        # 错误密码 / 不存在账号均 401 UNAUTHORIZED（不泄露账号是否存在）。
        self.request(
            "POST",
            "/api/auth/login",
            body={"student_no": "20261234", "password": "Wrong!pass"},
            expect_status=401,
            expect_error="UNAUTHORIZED",
        )
        self.request(
            "POST",
            "/api/auth/login",
            body={"student_no": "not_exist_user", "password": "Whatever!1"},
            expect_status=401,
            expect_error="UNAUTHORIZED",
        )

        # me 返回当前用户。
        me_resp = self.request("GET", "/api/auth/me", token=token, expect_status=200)
        self.assertEqual(me_resp.data["student_no"], "20261234")
        self.assertEqual(me_resp.data["role"], "user")
        self.assertNotIn("password_hash", me_resp.text)

        # 无 Token / 无效 Token 访问受保护接口 401。
        self.request(
            "GET", "/api/auth/me", expect_status=401, expect_error="UNAUTHORIZED"
        )
        self.request(
            "GET",
            "/api/auth/me",
            token="invalid-token-value",
            expect_status=401,
            expect_error="UNAUTHORIZED",
        )
        self.request(
            "GET", "/api/orders/mine", expect_status=401, expect_error="UNAUTHORIZED"
        )

        # 退出销毁当前 Token，退出后再访问 401。
        logout_resp = self.request(
            "POST", "/api/auth/logout", token=token, expect_status=200
        )
        self.assertEqual(logout_resp.data, {})
        self.request(
            "GET", "/api/auth/me", token=token, expect_status=401, expect_error="UNAUTHORIZED"
        )
        self.request(
            "POST", "/api/auth/logout", expect_status=401, expect_error="UNAUTHORIZED"
        )

    def test_tc01_demo_switch_and_rbac_isolation(self) -> None:
        # 演示切换：仅 is_demo=1 可免密切换，切换后签发真实 Token。
        session = self.demo_switch_session("run_top")
        demo_token = session["token"]
        self.assertEqual(session["user"]["student_no"], "run_top")
        self.assertTrue(session["user"]["is_demo"])
        self.assertEqual(self.me(demo_token)["student_no"], "run_top")

        # 不存在的账号 404；非演示账号 403 DEMO_ONLY_SWITCH。
        self.request(
            "POST",
            "/api/auth/demo-switch",
            body={"student_no": "nobody_here"},
            expect_status=404,
            expect_error="NOT_FOUND",
        )
        reg = self.register("20269999", "非演示同学")
        self.assertIs(reg["user"]["is_demo"], False)
        self.request(
            "POST",
            "/api/auth/demo-switch",
            body={"student_no": "20269999"},
            expect_status=403,
            expect_error="DEMO_ONLY_SWITCH",
        )
        self.request(
            "POST",
            "/api/auth/demo-switch",
            body={"student_no": None},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )

        stu_token = self.demo_switch("stu_zhang")
        admin_token = self.demo_switch("admin01")
        runner_token = self.demo_switch("run_top")

        # 游客访问受保护接口统一 401。
        for method, path in (
            ("GET", "/api/auth/me"),
            ("GET", "/api/orders/mine"),
            ("GET", "/api/orders/lobby"),
            ("GET", "/api/orders/runner"),
            ("GET", "/api/disputes"),
            ("GET", "/api/dashboard/overview"),
            ("GET", "/api/admin/runner-applications"),
            ("GET", "/api/runner/applications/mine"),
            ("GET", "/api/users/me/credit-logs"),
        ):
            self.request(method, path, expect_status=401, expect_error="UNAUTHORIZED")

        # 普通用户与管理员访问顺路大厅均 403。
        self.request(
            "GET",
            "/api/orders/lobby",
            token=stu_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )
        self.request(
            "GET",
            "/api/orders/lobby",
            token=admin_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )

        # 普通用户调用管理员接口 403 FORBIDDEN。
        self.request(
            "GET",
            "/api/admin/runner-applications",
            token=stu_token,
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            "/api/admin/runner-applications/5/review",
            token=stu_token,
            body={"decision": "APPROVED"},
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "PUT",
            "/api/pricing/rules",
            token=stu_token,
            body={"base_fee": 3.0},
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            "/api/admin/disputes/1/resolve",
            token=stu_token,
            body={"decision": "REJECT_CLAIM"},
            expect_status=403,
            expect_error="FORBIDDEN",
        )

        # 普通用户调用骑手接口 403 RUNNER_NOT_APPROVED（含抢单/延时）。
        self.request(
            "GET",
            "/api/orders/runner",
            token=stu_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )
        self.request(
            "POST",
            "/api/orders/1/grab",
            token=stu_token,
            body={},
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )
        self.request(
            "POST",
            "/api/orders/6/delay",
            token=stu_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )

        # 管理员不可发单/取消/抢单；但可访问管理接口。
        self.request(
            "POST",
            "/api/orders",
            token=admin_token,
            body=order_payload(),
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            "/api/orders/1/cancel",
            token=admin_token,
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            "/api/orders/1/grab",
            token=admin_token,
            body={},
            expect_status=403,
        )
        self.request(
            "GET",
            "/api/admin/runner-applications",
            token=admin_token,
            expect_status=200,
        )
        updated_rules = self.request(
            "PUT",
            "/api/pricing/rules",
            token=admin_token,
            body={"base_fee": 2.0},
            expect_status=200,
        )
        self.assertEqual(updated_rules.data["base_fee"], 2.0)

        # 认证骑手也不能调用管理员接口（角色隔离不以 runner_status 放宽）。
        self.request(
            "GET",
            "/api/admin/runner-applications",
            token=runner_token,
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        # 演示切换签发的 Token 具备真实权限边界：runner 令牌可用大厅，但不可审核。
        self.request(
            "GET", "/api/orders/lobby", token=runner_token, expect_status=200
        )


class Tc02RunnerApplicationTest(HttpTestCase):
    """TC-02 骑手实名申请与管理员审核流转。"""

    def test_tc02_runner_application_review_flow(self) -> None:
        reg = self.register("20260002", "王小明")
        user_token = reg["token"]
        user_id = reg["user"]["id"]

        # 未认证前不能访问大厅、不能抢单、不能查询骑手订单。
        self.request(
            "GET",
            "/api/orders/lobby",
            token=user_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )
        self.request(
            "POST",
            "/api/orders/1/grab",
            token=user_token,
            body={},
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )
        self.request(
            "GET",
            "/api/orders/runner",
            token=user_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )

        # 提交申请 201，runner_status 联动为 PENDING。
        app_resp = self.request(
            "POST",
            "/api/runner/applications",
            token=user_token,
            body={
                "real_name": "王小明",
                "id_card_masked": "3201********1234",
                "apply_note": "每日中午往返东区驿站与梅园宿舍区",
            },
            expect_status=201,
        )
        app = app_resp.data
        app_id = app["id"]
        self.assertEqual(app["user_id"], user_id)
        self.assertEqual(app["student_no"], "20260002")
        self.assertEqual(app["user_name"], "王小明")
        self.assertEqual(app["real_name"], "王小明")
        self.assertEqual(app["id_card_masked"], "3201********1234")
        self.assertEqual(app["apply_note"], "每日中午往返东区驿站与梅园宿舍区")
        self.assertEqual(app["status"], "PENDING")
        self.assertEqual(app["reject_reason"], "")
        self.assertIsNone(app["reviewed_by"])
        self.assertIsNone(app["reviewed_by_name"])
        self.assertIsNone(app["reviewed_at"])
        self.assertEqual(app["runner_status"], "PENDING")
        self.assertEqual(app["credit_score"], 85)
        self.assertEqual(self.db_user("20260002")["runner_status"], "PENDING")
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM runner_applications")), 6)

        # PENDING 期间重复提交 409 INVALID_STATE_TRANSITION。
        self.request(
            "POST",
            "/api/runner/applications",
            token=user_token,
            body={"real_name": "王小明", "id_card_masked": "3201********1234"},
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )
        # 审核通过前仍不可进入大厅。
        self.request(
            "GET",
            "/api/orders/lobby",
            token=user_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )

        # 我的申请列表。
        mine = self.request(
            "GET", "/api/runner/applications/mine", token=user_token, expect_status=200
        ).data
        self.assertEqual([item["id"] for item in mine], [app_id])

        # 管理员列表：?status=PENDING 过滤与 PENDING 优先排序。
        admin_token = self.demo_switch("admin01")
        admin_id = self.db_user("admin01")["id"]
        pending_list = self.request(
            "GET",
            "/api/admin/runner-applications?status=PENDING",
            token=admin_token,
            expect_status=200,
        ).data
        self.assertIn(app_id, [item["id"] for item in pending_list])
        self.assertTrue(all(item["status"] == "PENDING" for item in pending_list))
        all_list = self.request(
            "GET",
            "/api/admin/runner-applications",
            token=admin_token,
            expect_status=200,
        ).data
        statuses = [item["status"] for item in all_list]
        first_non_pending = next(
            (i for i, status in enumerate(statuses) if status != "PENDING"),
            len(statuses),
        )
        self.assertTrue(all(status != "PENDING" for status in statuses[first_non_pending:]))
        self.assertIn(app_id, [item["id"] for item in all_list[:first_non_pending]])

        # 管理员驳回：状态/理由/审核人/runner_status 联动。
        rejected = self.request(
            "POST",
            f"/api/admin/runner-applications/{app_id}/review",
            token=admin_token,
            body={"decision": "REJECTED", "reject_reason": "证件信息模糊，请重新上传"},
            expect_status=200,
        ).data
        self.assertEqual(rejected["status"], "REJECTED")
        self.assertEqual(rejected["reject_reason"], "证件信息模糊，请重新上传")
        self.assertEqual(rejected["reviewed_by"], admin_id)
        self.assertEqual(rejected["reviewed_by_name"], "平台管理员")
        self.assertIsNotNone(rejected["reviewed_at"])
        self.assertEqual(rejected["runner_status"], "REJECTED")
        self.assertEqual(self.db_user("20260002")["runner_status"], "REJECTED")

        # 重复审核 409 INVALID_STATE_TRANSITION。
        self.request(
            "POST",
            f"/api/admin/runner-applications/{app_id}/review",
            token=admin_token,
            body={"decision": "APPROVED"},
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )

        # 被驳回后重新提交 201，新工单 PENDING，历史申请保留。
        resubmit = self.request(
            "POST",
            "/api/runner/applications",
            token=user_token,
            body={
                "real_name": "王小明",
                "id_card_masked": "3201********1234",
                "apply_note": "已补充清晰证件照片",
            },
            expect_status=201,
        ).data
        app2_id = resubmit["id"]
        self.assertNotEqual(app2_id, app_id)
        self.assertEqual(resubmit["status"], "PENDING")
        self.assertEqual(resubmit["runner_status"], "PENDING")
        self.assertEqual(self.db_user("20260002")["runner_status"], "PENDING")
        mine = self.request(
            "GET", "/api/runner/applications/mine", token=user_token, expect_status=200
        ).data
        self.assertEqual([item["id"] for item in mine], [app2_id, app_id])

        # 审核中仍不可接单。
        self.request(
            "GET",
            "/api/orders/lobby",
            token=user_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )

        # 管理员通过：runner_status=APPROVED，可进入大厅并成功抢单。
        approved = self.request(
            "POST",
            f"/api/admin/runner-applications/{app2_id}/review",
            token=admin_token,
            body={"decision": "APPROVED"},
            expect_status=200,
        ).data
        self.assertEqual(approved["status"], "APPROVED")
        self.assertEqual(approved["runner_status"], "APPROVED")
        self.assertEqual(approved["reviewed_by"], admin_id)
        self.assertEqual(approved["reviewed_by_name"], "平台管理员")
        self.assertIsNotNone(approved["reviewed_at"])
        self.assertEqual(approved["reject_reason"], "")
        self.assertEqual(self.db_user("20260002")["runner_status"], "APPROVED")

        # 已 APPROVED 再次提交申请 409。
        self.request(
            "POST",
            "/api/runner/applications",
            token=user_token,
            body={"real_name": "王小明", "id_card_masked": "3201********1234"},
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )

        # 通过后大厅可访问，带评分字段；可抢单成功。
        lobby = self.request(
            "GET", "/api/orders/lobby", token=user_token, expect_status=200
        ).data
        self.assertIsInstance(lobby, list)
        self.assertTrue(any(item["id"] == 1 for item in lobby))
        for item in lobby:
            self.assertIn("match_score", item)
            self.assertIn("match_reasons", item)
        grabbed = self.request(
            "POST", "/api/orders/1/grab", token=user_token, body={}, expect_status=200
        ).data
        self.assertEqual(grabbed["status"], "ACCEPTED")
        self.assertEqual(grabbed["runner_id"], user_id)
        self.assertEqual(grabbed["runner"]["id"], user_id)
        self.assertEqual(self.db_order(1)["status"], "ACCEPTED")
        self.assertEqual(int(self.db_order(1)["runner_id"]), user_id)

        # status=REJECTED 过滤仅返回被驳回的历史工单。
        rejected_list = self.request(
            "GET",
            "/api/admin/runner-applications?status=REJECTED",
            token=admin_token,
            expect_status=200,
        ).data
        self.assertIn(app_id, [item["id"] for item in rejected_list])
        self.assertNotIn(app2_id, [item["id"] for item in rejected_list])

        # 管理员不可申请骑手资质。
        self.request(
            "POST",
            "/api/runner/applications",
            token=admin_token,
            body={"real_name": "平台管理员", "id_card_masked": "3201********0000"},
            expect_status=403,
            expect_error="FORBIDDEN",
        )


class Tc03CreditTierTest(HttpTestCase):
    """TC-03 四档信用边界、低信用发单限制与低信用举证。"""

    def test_tc03_four_tier_runner_limits(self) -> None:
        frozen_session = self.demo_switch_session("run_frozen")
        watch_session = self.demo_switch_session("run_watch")
        norm_session = self.demo_switch_session("run_norm")
        top_session = self.demo_switch_session("run_top")
        frozen_token = frozen_session["token"]
        watch_token = watch_session["token"]
        norm_token = norm_session["token"]
        top_token = top_session["token"]

        # 四档等级、上限与费率权益字段。
        frozen = frozen_session["user"]
        watch = watch_session["user"]
        norm = norm_session["user"]
        top = top_session["user"]
        self.assertEqual(
            (frozen["credit_score"], frozen["credit_tier"], frozen["max_active_orders"], frozen["is_high_credit"]),
            (52, "冻结禁接", 0, False),
        )
        self.assertEqual(
            (watch["credit_score"], watch["credit_tier"], watch["max_active_orders"], watch["is_high_credit"]),
            (72, "观察骑手", 1, False),
        )
        self.assertEqual(
            (norm["credit_score"], norm["credit_tier"], norm["max_active_orders"], norm["is_high_credit"]),
            (85, "正常骑手", 2, False),
        )
        self.assertEqual(
            (top["credit_score"], top["credit_tier"], top["max_active_orders"], top["is_high_credit"]),
            (95, "优质骑手", 3, True),
        )
        self.assertEqual(frozen["active_runner_orders"], 0)
        self.assertEqual(watch["active_runner_orders"], 1)  # seed 订单 6 PICKED_UP
        self.assertEqual(norm["active_runner_orders"], 1)   # seed 订单 5 ACCEPTED
        self.assertEqual(top["active_runner_orders"], 1)    # seed 订单 7 DELIVERED

        # run_frozen：信用 < 60，抢单 403 LOW_CREDIT_FORBIDDEN。
        self.request(
            "POST",
            "/api/orders/1/grab",
            token=frozen_token,
            body={},
            expect_status=403,
            expect_error="LOW_CREDIT_FORBIDDEN",
        )
        row = self.db_order(1)
        self.assertEqual(row["status"], "PENDING")
        self.assertIsNone(row["runner_id"])

        # run_watch：在途 1/1，抢单 409 RUNNER_ORDER_LIMIT。
        self.request(
            "POST",
            "/api/orders/1/grab",
            token=watch_token,
            body={},
            expect_status=409,
            expect_error="RUNNER_ORDER_LIMIT",
        )
        self.assertEqual(self.db_order(1)["status"], "PENDING")
        self.assertIsNone(self.db_order(1)["runner_id"])

        # run_norm：在途 1/2；先抢 1 单成功，再抢第 2 单 409。
        first = self.request(
            "POST", "/api/orders/1/grab", token=norm_token, body={}, expect_status=200
        ).data
        self.assertEqual(first["status"], "ACCEPTED")
        self.assertEqual(first["runner_id"], norm["id"])
        self.assertEqual(first["version"], 2)
        self.assertEqual(int(self.db_order(1)["runner_id"]), norm["id"])
        self.request(
            "POST",
            "/api/orders/2/grab",
            token=norm_token,
            body={},
            expect_status=409,
            expect_error="RUNNER_ORDER_LIMIT",
        )
        row2 = self.db_order(2)
        self.assertEqual(row2["status"], "PENDING")
        self.assertIsNone(row2["runner_id"])
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = 1 AND action = 'grab'")), 1)

        # run_top：初始在途 1/3；再抢 2 单成功，第 3 单 409。
        for order_id in (2, 3):
            grabbed = self.request(
                "POST", f"/api/orders/{order_id}/grab", token=top_token, body={}, expect_status=200
            ).data
            self.assertEqual(grabbed["status"], "ACCEPTED")
            self.assertEqual(grabbed["runner_id"], top["id"])
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM orders WHERE runner_id = ? AND status IN ('ACCEPTED','PICKED_UP','DELIVERED')", (top["id"],))),
            3,
        )
        self.request(
            "POST",
            "/api/orders/4/grab",
            token=top_token,
            body={},
            expect_status=409,
            expect_error="RUNNER_ORDER_LIMIT",
        )
        row4 = self.db_order(4)
        self.assertEqual(row4["status"], "PENDING")
        self.assertIsNone(row4["runner_id"])

    def test_tc03_low_credit_creator_limit_and_dispute_evidence(self) -> None:
        low_token = self.demo_switch("stu_low")
        low_user = self.me(low_token)
        self.assertEqual(low_user["credit_score"], 55)
        self.assertEqual(low_user["active_creator_orders"], 1)
        low_id = low_user["id"]

        # seed 订单 4 已是 stu_low 的唯一 PENDING 在途单。
        seed_order = self.db_order(4)
        self.assertEqual(seed_order["status"], "PENDING")
        self.assertEqual(int(seed_order["creator_id"]), low_id)

        # 低信用发单人已有 1 笔在途单，再发单 409 RUNNER_ORDER_LIMIT。
        body = order_payload(
            pickup_loc_id=3,
            drop_loc_id=8,
            package_size="SMALL",
            urgent_tip=0.0,
            pickup_code="L-100-01",
        )
        self.request(
            "POST",
            "/api/orders",
            token=low_token,
            body=body,
            expect_status=409,
            expect_error="RUNNER_ORDER_LIMIT",
        )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM orders")), 16)
        self.assertAlmostEqual(float(self.db_user("stu_low")["balance"]), 60.0, places=2)

        # 取消现有 PENDING 订单后，退还托管 2.0 并销毁明文取件码。
        cancel_resp = self.request(
            "POST", "/api/orders/4/cancel", token=low_token, expect_status=200
        )
        cancel_data = cancel_resp.data
        self.assertEqual(cancel_data["status"], "CANCELLED")
        self.assertIsNone(cancel_data["pickup_code"])
        self.assertEqual(self.db_order(4)["pickup_code"], "")
        self.assertAlmostEqual(float(self.db_user("stu_low")["balance"]), 62.0, places=2)
        refund_rows = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = 4 AND tx_type = 'ESCROW_REFUND'"
        )
        self.assertEqual(len(refund_rows), 1)
        self.assertEqual(refund_rows[0]["account_scope"], "user")
        self.assertEqual(int(refund_rows[0]["user_id"]), low_id)
        self.assertAlmostEqual(float(refund_rows[0]["amount"]), 2.0, places=2)

        # 取消后可再发 1 单 201，按当前规则计价 2.0。
        created = self.request(
            "POST", "/api/orders", token=low_token, body=body, expect_status=201
        ).data
        new_order_id = created["id"]
        self.assertEqual(created["status"], "PENDING")
        self.assertEqual(created["creator_id"], low_id)
        self.assertAlmostEqual(created["total_fee"], 2.0, places=2)
        self.assertIsNone(created["pickup_code"])  # PENDING 全员不下发明文取件码
        self.assertEqual(created["pickup_code_masked"], "L-****-01")
        verify_code = created["verify_code"]
        self.assertIsInstance(verify_code, str)
        self.assertEqual(len(verify_code), 4)
        self.assertTrue(verify_code.isdigit())
        self.assertTrue(1000 <= int(verify_code) <= 9999)
        self.assertAlmostEqual(float(self.db_user("stu_low")["balance"]), 60.0, places=2)

        # 又回到 1 笔在途单，第 2 笔发单再次 409。
        self.request(
            "POST",
            "/api/orders",
            token=low_token,
            body=body,
            expect_status=409,
            expect_error="RUNNER_ORDER_LIMIT",
        )

        # 让认证骑手接单，使订单进入可申诉状态（ACCEPTED）。
        runner_token = self.demo_switch("run_norm")
        runner_id = self.db_user("run_norm")["id"]
        grabbed = self.request(
            "POST", f"/api/orders/{new_order_id}/grab", token=runner_token, body={}, expect_status=200
        ).data
        self.assertEqual(grabbed["status"], "ACCEPTED")
        self.assertEqual(grabbed["runner_id"], runner_id)
        self.assertEqual(self.db_order(new_order_id)["status"], "ACCEPTED")

        # 低信用发单人纠纷举证不足 20 字：400 EVIDENCE_TOO_SHORT。
        short_body = {
            "order_id": new_order_id,
            "reason_type": "DAMAGED",
            "evidence_text": "太短了",
        }
        self.request(
            "POST",
            "/api/disputes",
            token=low_token,
            body=short_body,
            expect_status=400,
            expect_error="EVIDENCE_TOO_SHORT",
        )
        self.assertEqual(self.db_order(new_order_id)["status"], "ACCEPTED")
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM disputes")), 1)

        # 19 字仍不足。
        nineteen = ("一二三四五六七八九十" * 2)[:19]
        self.assertEqual(len(nineteen), 19)
        self.request(
            "POST",
            "/api/disputes",
            token=low_token,
            body={
                "order_id": new_order_id,
                "reason_type": "DAMAGED",
                "evidence_text": nineteen,
            },
            expect_status=400,
            expect_error="EVIDENCE_TOO_SHORT",
        )

        # 恰好 20 字：成功创建纠纷 201，订单冻结为 DISPUTED。
        exactly_twenty = "一二三四五六七八九十" * 2
        self.assertEqual(len(exactly_twenty), 20)
        dispute = self.request(
            "POST",
            "/api/disputes",
            token=low_token,
            body={
                "order_id": new_order_id,
                "reason_type": "DAMAGED",
                "evidence_text": exactly_twenty,
            },
            expect_status=201,
        ).data
        self.assertEqual(dispute["order_id"], new_order_id)
        self.assertEqual(dispute["status"], "OPEN")
        self.assertEqual(dispute["order_status"], "DISPUTED")
        self.assertEqual(dispute["claimant_id"], low_id)
        self.assertEqual(dispute["claimant_name"], "周同学")
        self.assertEqual(dispute["claimant_credit_score"], 55)
        self.assertIs(dispute["low_credit_claimant"], True)
        self.assertEqual(dispute["runner_id"], runner_id)
        self.assertEqual(dispute["runner_name"], "王同学")
        self.assertEqual(dispute["reason_type"], "DAMAGED")
        self.assertEqual(dispute["evidence_text"], exactly_twenty)
        self.assertEqual(dispute["runner_reply"], "")
        self.assertEqual(dispute["decision"], "")
        self.assertEqual(dispute["payout_amount"], 0.0)
        self.assertAlmostEqual(dispute["total_fee"], 2.0, places=2)
        self.assertIsNone(dispute["resolved_by"])
        self.assertIsNone(dispute["resolved_at"])
        frozen_order = self.db_order(new_order_id)
        self.assertEqual(frozen_order["status"], "DISPUTED")
        self.assertEqual(int(frozen_order["version"]), 3)  # create 1 + grab + open_dispute
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM disputes")), 2)


class Tc04PricingSnapshotTest(HttpTestCase):
    """TC-04 计价规则变更只影响新订单，历史订单严格按冻结快照结算。"""

    def test_tc04_pricing_snapshot_isolation(self) -> None:
        admin_token = self.demo_switch("admin01")
        creator_token = self.demo_switch("stu_zhang")

        # 默认计价规则（公开可读）。
        rules = self.request("GET", "/api/pricing/rules", expect_status=200).data
        self.assertEqual(rules["id"], 1)
        self.assertAlmostEqual(rules["base_fee"], 2.0, places=2)
        self.assertAlmostEqual(rules["cross_zone_fee"], 1.0, places=2)
        self.assertAlmostEqual(rules["peak_fee"], 1.0, places=2)
        self.assertAlmostEqual(rules["platform_rate"], 0.05, places=4)
        self.assertAlmostEqual(rules["high_credit_platform_rate"], 0.02, places=4)
        self.assertAlmostEqual(rules["insurance_rate"], 0.02, places=4)
        self.assertEqual(
            rules["size_fees"],
            {"SMALL": 0.0, "MEDIUM": 1.0, "LARGE": 2.5, "HEAVY": 4.0},
        )

        # 规则变更前创建订单 A：按默认规则计价 2.0 并冻结旧快照。
        order_a = self.request(
            "POST",
            "/api/orders",
            token=creator_token,
            body=order_payload(
                pickup_loc_id=1, drop_loc_id=5, package_size="SMALL", urgent_tip=0.0, pickup_code="A-001-01"
            ),
            expect_status=201,
        ).data
        order_a_id = order_a["id"]
        self.assertAlmostEqual(order_a["total_fee"], 2.0, places=2)
        snap_a = snapshot_of(order_a)
        self.assertAlmostEqual(snap_a["base_fee"], 2.0, places=2)
        self.assertAlmostEqual(snap_a["platform_rate"], 0.05, places=4)
        self.assertAlmostEqual(snap_a["total_fee"], 2.0, places=2)

        # 记录 seed 订单 7（DELIVERED）的旧快照与版本。
        old7 = self.db_order(7)
        self.assertEqual(old7["status"], "DELIVERED")
        self.assertAlmostEqual(float(old7["total_fee"]), 3.0, places=2)
        old7_snapshot = json.loads(old7["pricing_snapshot_json"])
        self.assertAlmostEqual(old7_snapshot["base_fee"], 2.0, places=2)
        self.assertAlmostEqual(old7_snapshot["platform_rate"], 0.05, places=4)
        old7_version = int(old7["version"])

        # 管理员修改 base_fee=3.0、platform_rate=0.08。
        updated = self.request(
            "PUT",
            "/api/pricing/rules",
            token=admin_token,
            body={"base_fee": 3.0, "platform_rate": 0.08},
            expect_status=200,
        ).data
        self.assertAlmostEqual(updated["base_fee"], 3.0, places=2)
        self.assertAlmostEqual(updated["platform_rate"], 0.08, places=4)
        self.assertAlmostEqual(updated["cross_zone_fee"], 1.0, places=2)
        self.assertAlmostEqual(updated["high_credit_platform_rate"], 0.02, places=4)
        self.assertAlmostEqual(updated["insurance_rate"], 0.02, places=4)
        self.assertEqual(updated["size_fees"], rules["size_fees"])
        public_rules = self.request("GET", "/api/pricing/rules", expect_status=200).data
        self.assertEqual(public_rules, updated)

        # 规则变更后新建订单 B：按新规则计价 3.0，冻结新快照。
        order_b = self.request(
            "POST",
            "/api/orders",
            token=creator_token,
            body=order_payload(
                pickup_loc_id=1, drop_loc_id=5, package_size="SMALL", urgent_tip=0.0, pickup_code="B-001-01"
            ),
            expect_status=201,
        ).data
        self.assertAlmostEqual(order_b["total_fee"], 3.0, places=2)
        snap_b = snapshot_of(order_b)
        self.assertAlmostEqual(snap_b["base_fee"], 3.0, places=2)
        self.assertAlmostEqual(snap_b["platform_rate"], 0.08, places=4)
        self.assertAlmostEqual(snap_b["high_credit_platform_rate"], 0.02, places=4)
        self.assertAlmostEqual(snap_b["insurance_rate"], 0.02, places=4)
        self.assertAlmostEqual(snap_b["total_fee"], 3.0, places=2)
        row_b = self.db_order(order_b["id"])
        self.assertAlmostEqual(float(row_b["total_fee"]), 3.0, places=2)
        self.assertEqual(json.loads(row_b["pricing_snapshot_json"]), snap_b)

        # 试算同样按新规则。
        quote = self.request(
            "POST",
            "/api/pricing/quote",
            token=creator_token,
            body={"pickup_loc_id": 1, "drop_loc_id": 5, "package_size": "SMALL"},
            expect_status=200,
        ).data
        self.assertAlmostEqual(quote["base_fee"], 3.0, places=2)
        self.assertAlmostEqual(quote["total_fee"], 3.0, places=2)
        self.assertAlmostEqual(quote["pricing_snapshot"]["platform_rate"], 0.08, places=4)
        self.assertEqual(
            [item["label"] for item in quote["breakdown"]],
            ["起步价", "跨区距离费", "规格阶梯费", "高峰/天气溢价", "加急赏金"],
        )
        self.assertEqual(
            [item["key"] for item in quote["breakdown"]],
            ["base_fee", "cross_zone_fee", "size_fee", "peak_fee", "urgent_tip"],
        )

        # 旧订单 A 与 seed 订单 7 的快照/总价/版本不受规则变更影响。
        detail_a = self.get_order(creator_token, order_a_id)
        self.assertAlmostEqual(detail_a["total_fee"], 2.0, places=2)
        self.assertAlmostEqual(detail_a["pricing_snapshot"]["base_fee"], 2.0, places=2)
        self.assertAlmostEqual(detail_a["pricing_snapshot"]["platform_rate"], 0.05, places=4)
        row7 = self.db_order(7)
        self.assertEqual(json.loads(row7["pricing_snapshot_json"]), old7_snapshot)
        self.assertAlmostEqual(float(row7["total_fee"]), 3.0, places=2)
        self.assertEqual(int(row7["version"]), old7_version)

        # 用 6194 核验 seed 订单 7：按旧快照 + run_top(95 分) 2% 低抽成结算。
        verified = self.request(
            "POST",
            "/api/orders/7/verify",
            token=creator_token,
            body={"verify_code": "6194"},
            expect_status=200,
        ).data
        self.assertEqual(verified["status"], "COMPLETED")
        self.assertAlmostEqual(verified["total_fee"], 3.0, places=2)
        self.assertAlmostEqual(verified["platform_fee"], 0.06, places=2)
        self.assertAlmostEqual(verified["insurance_fee"], 0.06, places=2)
        self.assertAlmostEqual(verified["runner_income"], 2.88, places=2)
        verified_snapshot = snapshot_of(verified)
        self.assertAlmostEqual(verified_snapshot["base_fee"], 2.0, places=2)
        self.assertAlmostEqual(verified_snapshot["platform_rate"], 0.05, places=4)
        self.assertAlmostEqual(verified_snapshot["high_credit_platform_rate"], 0.02, places=4)

        row7_after = self.db_order(7)
        self.assertEqual(row7_after["status"], "COMPLETED")
        self.assertAlmostEqual(float(row7_after["platform_fee"]), 0.06, places=2)
        self.assertAlmostEqual(float(row7_after["insurance_fee"]), 0.06, places=2)
        self.assertAlmostEqual(float(row7_after["runner_income"]), 2.88, places=2)

        # run_top 余额 150.0 + 2.88；平台池/保障金池各 +0.06（非按新费率 0.08 计算）。
        self.assertAlmostEqual(float(self.db_user("run_top")["balance"]), 152.88, places=2)
        self.assertAlmostEqual(self.db_pool_balance("platform"), 1.15, places=2)
        self.assertAlmostEqual(self.db_pool_balance("insurance"), 20.64, places=2)


class Tc05LobbyScoringTest(HttpTestCase):
    """TC-05 顺路评分可解释性与大厅脱敏。"""

    def test_tc05_lobby_match_scores_and_masking(self) -> None:
        runner_token = self.demo_switch("run_top")
        lobby_resp = self.request(
            "GET", "/api/orders/lobby", token=runner_token, expect_status=200
        )
        lobby = lobby_resp.data
        self.assertIsInstance(lobby, list)

        # 重置后 run_top 四笔 PENDING 评分严格为 100 / 60 / 30 / 10（created_at ASC 对应 id 1..4）。
        self.assertEqual([item["id"] for item in lobby], [1, 2, 3, 4])
        self.assertEqual([item["match_score"] for item in lobby], [100, 60, 30, 10])

        expected_reasons = {
            1: [
                "同驿站顺路(+40)",
                "同楼栋直达(+30)",
                "同片区顺带(+20)",
                "时窗充裕适配(+10)",
            ],
            2: ["同驿站顺路(+40)", "同片区顺带(+20)"],
            3: ["同片区顺带(+20)", "时窗充裕适配(+10)"],
            4: ["时窗充裕适配(+10)"],
        }
        reason_points = {
            "同驿站顺路(+40)": 40,
            "同楼栋直达(+30)": 30,
            "同片区顺带(+20)": 20,
            "时窗充裕适配(+10)": 10,
        }
        for item in lobby:
            self.assertEqual(item["match_reasons"], expected_reasons[item["id"]])
            self.assertEqual(
                sum(reason_points[reason] for reason in item["match_reasons"]),
                item["match_score"],
            )
            self.assertIsInstance(item["match_score"], int)
            self.assertTrue(0 <= item["match_score"] <= 100)
            self.assertEqual(item["status"], "PENDING")
            self.assertEqual(item["pickup_code_masked"], {
                1: "3-****-89",
                2: "1-****-12",
                3: "7-****-64",
                4: "4-****-53",
            }[item["id"]])

        # 排序：match_score DESC。
        scores = [item["match_score"] for item in lobby]
        self.assertEqual(scores, sorted(scores, reverse=True))

        # 大厅绝不返回取件码/核验码/计价快照/备注。
        for item in lobby:
            for forbidden in (
                "pickup_code",
                "verify_code",
                "pricing_snapshot",
                "pricing_snapshot_json",
                "note",
            ):
                self.assertNotIn(forbidden, item)
        for secret in ("3-102-89", "1-405-12", "7-208-64", "4-119-53", "2468"):
            self.assertNotIn(secret, lobby_resp.text)

        # 非骑手（普通用户与管理员）访问大厅 403；未登录 401。
        stu_token = self.demo_switch("stu_zhang")
        self.request(
            "GET",
            "/api/orders/lobby",
            token=stu_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )
        admin_token = self.demo_switch("admin01")
        self.request(
            "GET",
            "/api/orders/lobby",
            token=admin_token,
            expect_status=403,
            expect_error="RUNNER_NOT_APPROVED",
        )
        self.request(
            "GET", "/api/orders/lobby", expect_status=401, expect_error="UNAUTHORIZED"
        )


class Tc06ConcurrencyTest(HttpTestCase):
    """TC-06 20 线程并发抢单压测：严格 1×200 + 19×409、无 500。"""

    def test_tc06_twenty_thread_grab_concurrency(self) -> None:
        # 直接向临时库插入 20 个满足条件的认证骑手（复用一次口令哈希，再经 API 登录拿 Token）。
        now_s = now_str()
        password = "Race@1234"
        password_hash = hash_password(password)
        student_nos = [f"race_{index:02d}" for index in range(20)]
        with immediate_tx(self.db):
            for index, student_no in enumerate(student_nos):
                self.db.execute(
                    """
                    INSERT INTO users (
                        student_no, name, password_hash, role, runner_status,
                        credit_score, balance, is_demo, created_at
                    ) VALUES (?, ?, ?, 'user', 'APPROVED', 95, 100.0, 0, ?)
                    """,
                    (student_no, f"并发骑手{index:02d}", password_hash, now_s),
                )
        tokens: list[str] = []
        runner_ids: set[int] = set()
        for student_no in student_nos:
            session = self.login_session(student_no, password)
            self.assertEqual(session["user"]["runner_status"], "APPROVED")
            self.assertEqual(session["user"]["credit_score"], 95)
            tokens.append(session["token"])
            runner_ids.add(session["user"]["id"])
        self.assertEqual(len(runner_ids), 20)

        # 创建 1 笔 PENDING 订单。
        creator_token = self.demo_switch("stu_zhang")
        order = self.request(
            "POST",
            "/api/orders",
            token=creator_token,
            body=order_payload(
                pickup_loc_id=3,
                drop_loc_id=8,
                package_size="SMALL",
                urgent_tip=0.0,
                pickup_code="RACE-001",
                deadline_minutes=60,
            ),
            expect_status=201,
        ).data
        order_id = order["id"]
        self.assertEqual(order["status"], "PENDING")
        self.assertEqual(order["version"], 1)

        # Barrier 同时放行 20 个线程并发抢单。
        barrier = threading.Barrier(len(tokens))
        results: list[Any] = [None] * len(tokens)
        worker_errors: list[BaseException] = []

        def worker(index: int, token: str) -> None:
            try:
                barrier.wait(timeout=15)
                results[index] = self.raw_request(
                    "POST", f"/api/orders/{order_id}/grab", token=token, body={}
                )
            except BaseException as exc:  # noqa: BLE001 - 在线程内收集异常供主线程断言
                worker_errors.append(exc)

        threads = [
            threading.Thread(
                target=worker, args=(index, token), name=f"grab-race-{index}", daemon=True
            )
            for index, token in enumerate(tokens)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        self.assertFalse(
            any(thread.is_alive() for thread in threads),
            "并发抢单线程未在超时内结束（疑似死锁或连接阻塞）",
        )
        self.assertEqual(worker_errors, [], f"并发线程出现异常：{worker_errors!r}")

        responses = [item for item in results if isinstance(item, HttpResponse)]
        self.assertEqual(len(responses), len(tokens), "存在线程未返回 HTTP 响应")
        statuses = [response.status for response in responses]
        self.assertEqual(
            statuses.count(200),
            1,
            f"应严格 1 个线程成功，实际状态码分布：{statuses}",
        )
        self.assertEqual(
            statuses.count(409),
            19,
            f"应严格 19 个线程冲突，实际状态码分布：{statuses}",
        )
        self.assertNotIn(500, statuses, "并发抢单不得出现 500 错误")
        self.assertTrue(
            all(status in (200, 409) for status in statuses),
            f"存在非预期状态码：{statuses}",
        )

        for response in responses:
            self.assertIsInstance(response.payload, dict)
            if response.status == 200:
                self.assertIs(response.ok, True)
                self.assertEqual(response.data["status"], "ACCEPTED")
                self.assertIn(response.data["runner_id"], runner_ids)
            else:
                self.assertIs(response.ok, False)
                self.assertEqual(response.error_code, "ORDER_ALREADY_TAKEN")

        # 数据库层面：仅 1 名骑手中标、version 仅 +1、grab 日志仅 1 条。
        row = self.db_order(order_id)
        self.assertEqual(row["status"], "ACCEPTED")
        self.assertEqual(int(row["version"]), 2, "并发抢单成功后 version 只能 +1")
        self.assertIsNotNone(row["runner_id"])
        self.assertIn(int(row["runner_id"]), runner_ids)
        self.assertIsNotNone(row["accepted_at"])
        winner_id = int(row["runner_id"])
        grab_logs = self.fetch_all(
            "SELECT * FROM order_logs WHERE order_id = ? AND action = 'grab'", (order_id,)
        )
        self.assertEqual(len(grab_logs), 1, "grab 日志必须严格 1 条")
        self.assertEqual(int(grab_logs[0]["operator_id"]), winner_id)
        self.assertEqual(grab_logs[0]["from_status"], "PENDING")
        self.assertEqual(grab_logs[0]["to_status"], "ACCEPTED")
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM orders WHERE id = ? AND version != 2", (order_id,))),
            0,
        )


class Tc07PickupCodeTest(HttpTestCase):
    """TC-07 取件码脱敏、履约可见性与终态销毁。"""

    def test_tc07_pickup_code_masking_and_destruction(self) -> None:
        creator_token = self.demo_switch("stu_zhang")        # 订单 1 发单人
        winner_token = self.demo_switch("run_norm")          # 抢单中标骑手
        unrelated_user_token = self.demo_switch("stu_li")    # 普通无关用户
        unrelated_runner_token = self.demo_switch("run_top") # 认证但无关的骑手
        admin_token = self.demo_switch("admin01")

        # 大厅无 pickup_code/verify_code，也无明文取件码。
        lobby_resp = self.request(
            "GET", "/api/orders/lobby", token=unrelated_runner_token, expect_status=200
        )
        for item in lobby_resp.data:
            self.assertNotIn("pickup_code", item)
            self.assertNotIn("verify_code", item)
        self.assertNotIn("3-102-89", lobby_resp.text)

        seed_row = self.db_order(1)
        self.assertEqual(seed_row["status"], "PENDING")
        self.assertEqual(seed_row["pickup_code"], "3-102-89")
        self.assertEqual(seed_row["pickup_code_masked"], "3-****-89")

        # PENDING 详情：任何角色（发单人/潜在骑手/无关用户/无关骑手/管理员）pickup_code 均为 null。
        for token, label in (
            (creator_token, "发单人"),
            (winner_token, "潜在骑手"),
            (unrelated_user_token, "无关普通用户"),
            (unrelated_runner_token, "无关骑手"),
            (admin_token, "管理员"),
        ):
            detail = self.get_order(token, 1)
            self.assertIsNone(
                detail["pickup_code"], f"{label} 在 PENDING 详情不应看到明文取件码"
            )
            self.assertEqual(detail["pickup_code_masked"], "3-****-89")

        # verify_code 仅发单人可见。
        self.assertEqual(self.get_order(creator_token, 1)["verify_code"], "2468")
        for token in (
            winner_token,
            unrelated_user_token,
            unrelated_runner_token,
            admin_token,
        ):
            self.assertIsNone(self.get_order(token, 1)["verify_code"])

        # 抢单成功后：中标骑手立刻可见明文取件码，但看不到核验码。
        grabbed = self.request(
            "POST", "/api/orders/1/grab", token=winner_token, body={}, expect_status=200
        ).data
        self.assertEqual(grabbed["status"], "ACCEPTED")
        self.assertEqual(grabbed["pickup_code"], "3-102-89")
        self.assertIsNone(grabbed["verify_code"])

        # 抢单后：发单人、中标骑手、管理员可见明文；无关用户 null。
        creator_detail = self.get_order(creator_token, 1)
        self.assertEqual(creator_detail["status"], "ACCEPTED")
        self.assertEqual(creator_detail["pickup_code"], "3-102-89")
        self.assertEqual(creator_detail["verify_code"], "2468")
        self.assertEqual(creator_detail["pickup_code_masked"], "3-****-89")

        winner_detail = self.get_order(winner_token, 1)
        self.assertEqual(winner_detail["pickup_code"], "3-102-89")
        self.assertIsNone(winner_detail["verify_code"])
        self.assertEqual(winner_detail["pickup_code_masked"], "3-****-89")

        admin_detail = self.get_order(admin_token, 1)
        self.assertEqual(admin_detail["pickup_code"], "3-102-89")
        self.assertIsNone(admin_detail["verify_code"])

        for token in (unrelated_user_token, unrelated_runner_token):
            detail = self.get_order(token, 1)
            self.assertIsNone(detail["pickup_code"])
            self.assertIsNone(detail["verify_code"])
            self.assertEqual(detail["pickup_code_masked"], "3-****-89")

        # 取件与送达履约中仍只有相关方可见明文。
        picked = self.request(
            "POST",
            "/api/orders/1/pickup",
            token=winner_token,
            body={"pickup_proof": "已核对驿站出库码 3-102-89"},
            expect_status=200,
        ).data
        self.assertEqual(picked["status"], "PICKED_UP")
        self.assertEqual(picked["pickup_code"], "3-102-89")
        delivered = self.request(
            "POST", "/api/orders/1/deliver", token=winner_token, expect_status=200
        ).data
        self.assertEqual(delivered["status"], "DELIVERED")
        self.assertEqual(delivered["pickup_code"], "3-102-89")
        self.assertIsNone(delivered["verify_code"])

        # 核验进入终态：数据库 pickup_code 置空、详情 null、masked 保留。
        verified = self.request(
            "POST",
            "/api/orders/1/verify",
            token=creator_token,
            body={"verify_code": "2468"},
            expect_status=200,
        ).data
        self.assertEqual(verified["status"], "COMPLETED")
        self.assertIsNone(verified["pickup_code"])
        self.assertEqual(verified["pickup_code_masked"], "3-****-89")
        row = self.db_order(1)
        self.assertEqual(row["pickup_code"], "")
        self.assertEqual(row["pickup_code_masked"], "3-****-89")
        for token in (creator_token, winner_token, admin_token, unrelated_user_token):
            detail = self.get_order(token, 1)
            self.assertIsNone(detail["pickup_code"])
            self.assertEqual(detail["pickup_code_masked"], "3-****-89")

        # 所有终态订单在库中的明文取件码均已销毁；seed 终态订单同样为 ''。
        terminal_rows = self.fetch_all(
            "SELECT id, status, pickup_code FROM orders WHERE status IN ('COMPLETED','CANCELLED','RESOLVED_REFUND','RESOLVED_RELEASE')"
        )
        self.assertTrue(terminal_rows)
        for terminal_row in terminal_rows:
            self.assertEqual(
                terminal_row["pickup_code"],
                "",
                f"终态订单 {terminal_row['id']}（{terminal_row['status']}）明文取件码未销毁",
            )

        # 未登录访问详情 401。
        self.request(
            "GET", "/api/orders/1", expect_status=401, expect_error="UNAUTHORIZED"
        )


class Tc08VerifyTest(HttpTestCase):
    """TC-08 核验错误码、合法状态与防重复结算。"""

    def test_tc08_verify_wrong_code_and_no_double_settlement(self) -> None:
        creator_token = self.demo_switch("stu_zhang")
        runner_token = self.demo_switch("run_top")
        outsider_token = self.demo_switch("stu_li")
        admin_token = self.demo_switch("admin01")

        order_row = self.db_order(7)
        self.assertEqual(order_row["status"], "DELIVERED")
        self.assertEqual(order_row["verify_code"], "6194")
        self.assertAlmostEqual(float(order_row["total_fee"]), 3.0, places=2)
        version_before = int(order_row["version"])
        run_top_id = int(self.db_user("run_top")["id"])
        balance_before = round(float(self.db_user("run_top")["balance"]), 2)
        credit_before = int(self.db_user("run_top")["credit_score"])
        tx_count_before = int(self.scalar("SELECT COUNT(*) FROM fund_transactions"))
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE order_id = 7 AND tx_type = 'RUNNER_SETTLE'")),
            0,
        )

        # 错误核验码 400 INVALID_VERIFY_CODE，无任何状态/资金变化。
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=creator_token,
            body={"verify_code": "0000"},
            expect_status=400,
            expect_error="INVALID_VERIFY_CODE",
        )
        row = self.db_order(7)
        self.assertEqual(row["status"], "DELIVERED")
        self.assertEqual(int(row["version"]), version_before)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), tx_count_before)
        self.assertAlmostEqual(float(self.db_user("run_top")["balance"]), balance_before, places=2)

        # 非发单人/非中标骑手（含管理员）提交正确核验码一律 403 FORBIDDEN。
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=outsider_token,
            body={"verify_code": "6194"},
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=admin_token,
            body={"verify_code": "6194"},
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.assertEqual(self.db_order(7)["status"], "DELIVERED")

        # 缺失/非字符串核验码 400 INVALID_PARAMS。
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=creator_token,
            body={"verify_code": None},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=creator_token,
            body={"verify_code": 6194},
            expect_status=400,
            expect_error="INVALID_PARAMS",
        )

        # 正确核验：状态 COMPLETED，按快照分账（run_top 95 分 → 2%）。
        verified = self.request(
            "POST",
            "/api/orders/7/verify",
            token=creator_token,
            body={"verify_code": "6194"},
            expect_status=200,
        ).data
        self.assertEqual(verified["status"], "COMPLETED")
        self.assertIsNotNone(verified["completed_at"])
        self.assertIsNone(verified["pickup_code"])
        self.assertAlmostEqual(verified["platform_fee"], 0.06, places=2)
        self.assertAlmostEqual(verified["insurance_fee"], 0.06, places=2)
        self.assertAlmostEqual(verified["runner_income"], 2.88, places=2)

        row = self.db_order(7)
        self.assertEqual(row["status"], "COMPLETED")
        self.assertEqual(row["pickup_code"], "")
        self.assertIsNotNone(row["completed_at"])
        self.assertEqual(int(row["version"]), version_before + 1)
        self.assertAlmostEqual(float(row["platform_fee"]), 0.06, places=2)
        self.assertAlmostEqual(float(row["insurance_fee"]), 0.06, places=2)
        self.assertAlmostEqual(float(row["runner_income"]), 2.88, places=2)

        expected_balance = round(balance_before + 2.88, 2)
        self.assertAlmostEqual(float(self.db_user("run_top")["balance"]), expected_balance, places=2)
        self.assertEqual(int(self.db_user("run_top")["credit_score"]), credit_before + 1)

        # 骑手结算流水仅 1 条，三账各 1 条。
        settle_rows = self.fetch_all(
            "SELECT * FROM fund_transactions WHERE order_id = 7 AND tx_type = 'RUNNER_SETTLE'"
        )
        self.assertEqual(len(settle_rows), 1)
        self.assertEqual(settle_rows[0]["account_scope"], "runner")
        self.assertEqual(int(settle_rows[0]["user_id"]), run_top_id)
        self.assertAlmostEqual(float(settle_rows[0]["amount"]), 2.88, places=2)
        self.assertAlmostEqual(float(settle_rows[0]["balance_after"]), expected_balance, places=2)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE order_id = 7 AND tx_type = 'PLATFORM_FEE'")),
            1,
        )
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE order_id = 7 AND tx_type = 'INSURANCE_IN'")),
            1,
        )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), tx_count_before + 3)
        verify_logs = self.fetch_all(
            "SELECT * FROM credit_logs WHERE order_id = 7 AND user_id = ?", (run_top_id,)
        )
        self.assertEqual(len(verify_logs), 1)
        self.assertEqual(int(verify_logs[0]["delta"]), 1)
        self.assertEqual(verify_logs[0]["reason"], "按时送达核验结算")

        # 二次重放（发单人与中标骑手）均 409 INVALID_STATE_TRANSITION，余额/信用/流水不重复。
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=creator_token,
            body={"verify_code": "6194"},
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )
        self.request(
            "POST",
            "/api/orders/7/verify",
            token=runner_token,
            body={"verify_code": "6194"},
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )
        row = self.db_order(7)
        self.assertEqual(row["status"], "COMPLETED")
        self.assertEqual(int(row["version"]), version_before + 1)
        self.assertAlmostEqual(float(self.db_user("run_top")["balance"]), expected_balance, places=2)
        self.assertEqual(int(self.db_user("run_top")["credit_score"]), credit_before + 1)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM fund_transactions WHERE order_id = 7 AND tx_type = 'RUNNER_SETTLE'")),
            1,
        )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM fund_transactions")), tx_count_before + 3)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM credit_logs WHERE order_id = 7")), 1)
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = 7 AND action = 'verify'")), 1)


class Tc09GuardsTest(HttpTestCase):
    """TC-09 禁抢自单、状态守卫与重复评价。"""

    def test_tc09_pending_order_deliver_is_illegal_state_transition(self) -> None:
        """对 PENDING 订单直接调用 deliver：design/04 TC-09 要求非法状态跃迁返回 409。"""
        runner_token = self.demo_switch("run_top")
        response = self.raw_request("POST", "/api/orders/1/deliver", token=runner_token)
        self.assert_error(response, 409, "INVALID_STATE_TRANSITION")
        self.assertEqual(self.db_order(1)["status"], "PENDING")

    def test_tc09_self_grab_state_guards_and_review(self) -> None:
        run_top_token = self.demo_switch("run_top")
        run_norm_token = self.demo_switch("run_norm")
        creator_token = self.demo_switch("stu_zhang")
        admin_token = self.demo_switch("admin01")
        run_top_id = int(self.db_user("run_top")["id"])
        run_norm_id = int(self.db_user("run_norm")["id"])
        creator_id = int(self.db_user("stu_zhang")["id"])

        # 1) 禁抢自单：run_top 发布订单后自己抢单 403 FORBIDDEN。
        self_order = self.request(
            "POST",
            "/api/orders",
            token=run_top_token,
            body=order_payload(
                pickup_loc_id=1, drop_loc_id=5, package_size="SMALL", urgent_tip=0.0, pickup_code="SELF-001"
            ),
            expect_status=201,
        ).data
        self_order_id = self_order["id"]
        self.assertEqual(self_order["creator_id"], run_top_id)
        self.request(
            "POST",
            f"/api/orders/{self_order_id}/grab",
            token=run_top_token,
            body={},
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        row = self.db_order(self_order_id)
        self.assertEqual(row["status"], "PENDING")
        self.assertIsNone(row["runner_id"])
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM order_logs WHERE order_id = ? AND action = 'grab'", (self_order_id,))), 0)

        # 2) 状态守卫：对 ACCEPTED（尚未取件）订单直接 deliver 409 INVALID_STATE_TRANSITION。
        self.request(
            "POST",
            "/api/orders/5/deliver",
            token=run_norm_token,
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )
        self.assertEqual(self.db_order(5)["status"], "ACCEPTED")

        # 3) 准备一笔可评价的 COMPLETED 订单（新建 → 抢单 → 取件 → 送达 → 核验）。
        new_order = self.request(
            "POST",
            "/api/orders",
            token=creator_token,
            body=order_payload(
                pickup_loc_id=1, drop_loc_id=5, package_size="SMALL", urgent_tip=0.0, pickup_code="REVIEW-001"
            ),
            expect_status=201,
        ).data
        order_id = new_order["id"]
        verify_code = new_order["verify_code"]
        self.assertEqual(new_order["creator_id"], creator_id)
        grabbed = self.request(
            "POST", f"/api/orders/{order_id}/grab", token=run_norm_token, body={}, expect_status=200
        ).data
        self.assertEqual(grabbed["status"], "ACCEPTED")
        self.assertEqual(grabbed["runner_id"], run_norm_id)
        self.request(
            "POST",
            f"/api/orders/{order_id}/pickup",
            token=run_norm_token,
            body={"pickup_proof": "已核对取件凭证"},
            expect_status=200,
        )
        self.request(
            "POST", f"/api/orders/{order_id}/deliver", token=run_norm_token, expect_status=200
        )
        credit_before_verify = int(self.db_user("run_norm")["credit_score"])
        completed = self.request(
            "POST",
            f"/api/orders/{order_id}/verify",
            token=creator_token,
            body={"verify_code": verify_code},
            expect_status=200,
        ).data
        self.assertEqual(completed["status"], "COMPLETED")
        # 新建单按时送达：核验 +1；随后评价好评再 +1。
        credit_after_verify = int(self.db_user("run_norm")["credit_score"])
        self.assertEqual(credit_after_verify, credit_before_verify + 1)

        # 非发单人（含中标骑手与管理员）评价 403 FORBIDDEN。
        self.request(
            "POST",
            f"/api/orders/{order_id}/review",
            token=run_norm_token,
            body={"rating": 5},
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.request(
            "POST",
            f"/api/orders/{order_id}/review",
            token=admin_token,
            body={"rating": 5},
            expect_status=403,
            expect_error="FORBIDDEN",
        )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM reviews WHERE order_id = ?", (order_id,))), 0)

        # rating 非法（0/6/true/"5"/null）400 INVALID_PARAMS，不写入评价、不扣/加分。
        for bad_rating in (0, 6, True, "5", None):
            self.request(
                "POST",
                f"/api/orders/{order_id}/review",
                token=creator_token,
                body={"rating": bad_rating},
                expect_status=400,
                expect_error="INVALID_PARAMS",
            )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM reviews WHERE order_id = ?", (order_id,))), 0)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), credit_after_verify)

        # 第一次评价 201：写入 review、骑手信用 +1、credit_logs 一条好评奖励。
        review_resp = self.request(
            "POST",
            f"/api/orders/{order_id}/review",
            token=creator_token,
            body={"rating": 5, "comment": "取件很及时，包装完好！"},
            expect_status=201,
        )
        review_data = review_resp.data
        review = review_data["review"]
        self.assertEqual(review["order_id"], order_id)
        self.assertEqual(review["reviewer_id"], creator_id)
        self.assertEqual(review["target_user_id"], run_norm_id)
        self.assertEqual(review["rating"], 5)
        self.assertEqual(review["comment"], "取件很及时，包装完好！")
        self.assertEqual(review["credit_delta"], 1)
        self.assertEqual(review_data["order"]["status"], "COMPLETED")
        self.assertEqual(review_data["order"]["review"]["id"], review["id"])
        credit_after_review = int(self.db_user("run_norm")["credit_score"])
        self.assertEqual(credit_after_review, credit_after_verify + 1)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM credit_logs WHERE order_id = ? AND user_id = ? AND reason = '发单人好评奖励'", (order_id, run_norm_id))),
            1,
        )

        # 第二次评价 409 DUPLICATE_REVIEW，信用只 +1 一次。
        self.request(
            "POST",
            f"/api/orders/{order_id}/review",
            token=creator_token,
            body={"rating": 5},
            expect_status=409,
            expect_error="DUPLICATE_REVIEW",
        )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM reviews WHERE order_id = ?", (order_id,))), 1)
        self.assertEqual(int(self.db_user("run_norm")["credit_score"]), credit_after_review)
        self.assertEqual(
            int(self.scalar("SELECT COUNT(*) FROM credit_logs WHERE order_id = ? AND user_id = ? AND reason = '发单人好评奖励'", (order_id, run_norm_id))),
            1,
        )
        self.assertEqual(int(self.scalar("SELECT COUNT(*) FROM credit_logs WHERE order_id = ?", (order_id,))), 2)

        # 未完结（PENDING）订单不可评价 409 INVALID_STATE_TRANSITION。
        self.request(
            "POST",
            "/api/orders/1/review",
            token=creator_token,
            body={"rating": 5},
            expect_status=409,
            expect_error="INVALID_STATE_TRANSITION",
        )


__all__ = [
    "Tc01AuthRbacTest",
    "Tc02RunnerApplicationTest",
    "Tc03CreditTierTest",
    "Tc04PricingSnapshotTest",
    "Tc05LobbyScoringTest",
    "Tc06ConcurrencyTest",
    "Tc07PickupCodeTest",
    "Tc08VerifyTest",
    "Tc09GuardsTest",
]
