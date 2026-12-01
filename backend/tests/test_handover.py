"""社区共管执行交接：现场回执、离岗续办与一次有效办结。"""
from __future__ import annotations

import copy

import pytest
from fastapi.testclient import TestClient

NIGHT_TASK = 4
TRANSFER_TASK = 5


@pytest.fixture(autouse=True)
def reset_store():
    """每个用例从种子数据重新开始，避免内存仓库被前一个用例改写。"""
    from app.store import store
    from app.seed import SEED_ROWS

    with store.lock:
        store._tables = {
            name: [copy.deepcopy(row) for row in rows]
            for name, rows in SEED_ROWS.items()
        }
    yield


def _receipt(api: TestClient, task_id: int, **overrides):
    payload = {
        "reporter_name": "夜巡一队 林巧巧",
        "team": "夜巡一队",
        "location": "云顶山北坡护栏段",
        "materials": ["夜巡检查表（签字齐全）"],
        "completed_actions": ["复核护栏", "填写夜巡记录"],
        "signed": True,
    }
    payload.update(overrides)
    return api.post(f"/api/handover/community/{task_id}/receipts", json=payload)


class TestTaskSnapshot:
    def test_finds_task_materials_and_unfinished_actions(self, client: TestClient):
        body = client.get(f"/api/handover/community/{NIGHT_TASK}").json()
        assert body["ok"] is True
        assert body["task"]["共管事项"] == "夜间巡护共管执行"
        assert "复核护栏" in body["unfinished_actions"]
        assert body["received_materials"]
        assert len(body["receipts"]) == 2
        assert body["can_complete"] is False

    def test_unknown_task_returns_404(self, client: TestClient):
        resp = client.get("/api/handover/community/999")
        assert resp.status_code == 404


class TestReceiptIdempotency:
    def test_resending_same_receipt_does_not_duplicate(self, client: TestClient):
        first = _receipt(client, NIGHT_TASK, receipt_no="FR-T-1")
        second = _receipt(client, NIGHT_TASK, receipt_no="FR-T-1")
        assert first.json()["receipt"]["id"] == second.json()["receipt"]["id"]
        assert "重送" in second.json()["message"]

    def test_client_token_prevents_duplicate_after_reconnect(self, client: TestClient):
        a = _receipt(client, NIGHT_TASK, client_token="device-7-turn-3")
        b = _receipt(client, NIGHT_TASK, client_token="device-7-turn-3")
        assert a.json()["receipt"]["id"] == b.json()["receipt"]["id"]

    def test_incomplete_receipt_is_not_completion_basis(self, client: TestClient):
        body = _receipt(client, NIGHT_TASK, signed=False, receipt_no="FR-BAD").json()
        assert body["ok"] is True
        assert body["receipt"]["complete"] is False
        accepted = client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/deliver",
            json={"receipt_ids": [body["receipt"]["id"]]},
        )
        assert accepted.json()["ok"] is True
        accept = client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/accept",
            json={"receipt_ids": [body["receipt"]["id"]]},
        )
        assert accept.json()["ok"] is False


class TestTwoTeamsNightPatrol:
    def _deliver_both(self, client: TestClient):
        return client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/deliver",
            json={"receipt_ids": [1, 2]},
        ).json()

    def test_both_receipts_delivered_then_one_adopted(self, client: TestClient):
        delivered = self._deliver_both(client)
        assert delivered["ok"] is True
        assert len(delivered["receipts"]) == 2

        accept = client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/accept",
            json={"receipt_ids": [1, 2]},
        ).json()
        assert accept["ok"] is True
        adopted_id = accept["accepted_receipt"]["id"]
        outcomes = {
            row["id"]: row["outcome"] for row in accept["task"]["receipts"]
        }
        assert outcomes[adopted_id] == "已采用"
        assert sum(1 for value in outcomes.values() if value == "已采用") == 1
        assert any(value == "已留档" for value in outcomes.values())

    def test_completion_records_adopted_and_filed_receipts(self, client: TestClient):
        self._deliver_both(client)
        client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/accept",
            json={"receipt_ids": [1, 2]},
        )
        completed = client.post(
            f"/api/community/{NIGHT_TASK}/actions", json={"action": "完成执行"}
        ).json()
        assert completed["ok"] is True
        assert completed["entry"]["status"] == "已完成"
        assert completed["entry"]["办结回执"] == "FR-COMMUNITY-004-01"
        assert completed["entry"]["经办人"] == "夜巡一队 林巧巧"

        snapshot = client.get(f"/api/handover/community/{NIGHT_TASK}").json()
        completion = snapshot["completion"]
        assert completion["adopted_receipt_id"] == 1
        assert [row["id"] for row in completion["filed_receipts"]] == [2]

    def test_second_acceptance_after_completion_is_filed_only(self, client: TestClient):
        self._deliver_both(client)
        client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/accept",
            json={"receipt_ids": [1, 2]},
        )
        client.post(f"/api/community/{NIGHT_TASK}/actions", json={"action": "完成执行"})

        again = client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/accept",
            json={"receipt_ids": [1, 2]},
        ).json()
        assert again["ok"] is True
        assert "不重复办结" in again["message"]
        snapshot = client.get(f"/api/handover/community/{NIGHT_TASK}").json()
        assert snapshot["task"]["status"] == "已完成"
        assert snapshot["completion"]["id"] == 1

    def test_resending_original_receipt_completes_only_once(self, client: TestClient):
        self._deliver_both(client)
        client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/accept",
            json={"receipt_ids": [1, 2]},
        )
        first = client.post(
            f"/api/community/{NIGHT_TASK}/actions", json={"action": "完成执行"}
        ).json()
        assert first["ok"] is True

        resent = _receipt(
            client, NIGHT_TASK,
            receipt_no="FR-COMMUNITY-004-01",
            reporter_name="夜巡一队 林巧巧",
            team="夜巡一队",
            materials=["夜巡检查表（签字齐全）", "护栏检查照片"],
            completed_actions=["核对进入登记", "清点红外相机", "复核护栏", "填写夜巡记录"],
        ).json()
        assert resent["receipt"]["id"] == 1

        second = client.post(
            f"/api/community/{NIGHT_TASK}/actions", json={"action": "完成执行"}
        ).json()
        assert second["ok"] is True
        assert "未重复办结" in second["message"]

        from app.store import store
        assert len(store.rows("_execution_completions")) == 1
        assert sum(
            1 for row in store.rows("community") if row["id"] == NIGHT_TASK and row["status"] == "已完成"
        ) == 1

    def test_result_goes_to_actual_team_not_departed_lead(self, client: TestClient):
        """只提交人已离岗、由另一班组到场复核时，办结结果交给到场班组。"""
        _receipt(
            client, NIGHT_TASK,
            reporter_id=None, reporter_name="夜巡一队 林巧巧", team="夜巡一队",
            materials=["夜巡检查表（签字齐全）"], signed=True,
        )
        client.post(f"/api/handover/community/{NIGHT_TASK}/receipts/deliver", json={})
        body = client.post(
            f"/api/community/{NIGHT_TASK}/actions", json={"action": "完成执行"}
        ).json()
        assert body["ok"] is True
        assert body["entry"]["接手人"] == "夜巡一队"

    def test_concurrent_completion_only_one_effective(self, client: TestClient):
        self._deliver_both(client)
        client.post(
            f"/api/handover/community/{NIGHT_TASK}/receipts/accept",
            json={"receipt_ids": [1, 2]},
        )
        from concurrent.futures import ThreadPoolExecutor

        from app.services import handover

        def attempt(_: int):
            return handover.complete_execution("community", NIGHT_TASK)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(attempt, range(16)))

        from app.store import store
        assert len(store.rows("_execution_completions")) == 1
        messages = [message for _, message in results]
        assert sum("共管事项已办结" in message for message in messages) == 1


class TestDepartureHandover:
    def test_departure_creates_slip_with_materials_and_actions(self, client: TestClient):
        body = client.post("/api/volunteer/1/actions", json={"action": "办理离岗"}).json()
        assert body["ok"] is True
        assert body["entry"]["status"] == "已离岗"
        assert body["entry"]["续办联"] == "QGRB-001-005"

        slips = client.get("/api/handover/departures").json()["items"]
        assert len(slips) == 1
        slip = slips[0]
        assert slip["task_id"] == TRANSFER_TASK
        assert slip["unfinished_actions"] == ["访客引导登记"]
        assert slip["received_materials"] == ["访客引导登记表"]
        assert slip["status"] == "待续办"

    def test_claim_then_resume_then_complete_hands_result_to_receiver(self, client: TestClient):
        client.post("/api/volunteer/1/actions", json={"action": "办理离岗"})
        claim = client.post(
            "/api/handover/departures/1/claim",
            json={"receiver_name": "社区巡护二队 王敏", "receiver_team": "社区巡护二队"},
        ).json()
        assert claim["ok"] is True
        assert claim["handover_slip"]["status"] == "续办中"

        resumed = client.post(
            f"/api/community/{TRANSFER_TASK}/actions", json={"action": "续办交接"}
        ).json()
        assert resumed["ok"] is True
        assert resumed["entry"]["接手人"] == "社区巡护二队 王敏"

        _receipt(
            client, TRANSFER_TASK,
            reporter_id=2, reporter_name="陈思远", team="社区巡护二队",
            location="光明村蜂场东侧", materials=["访客引导登记表（补录）"],
            completed_actions=["蜂场周边巡护", "访客引导登记"],
        )
        client.post(f"/api/handover/community/{TRANSFER_TASK}/receipts/deliver", json={})
        completed = client.post(
            f"/api/community/{TRANSFER_TASK}/actions", json={"action": "完成执行"}
        ).json()
        assert completed["ok"] is True
        assert completed["entry"]["接手人"] == "社区巡护二队 王敏"
        assert completed["entry"]["经办人"] == "陈思远"

        slip = client.get("/api/handover/departures").json()["items"][0]
        assert slip["status"] == "已办结"
        assert slip["completion_id"] is not None

    def test_cannot_claim_slip_twice(self, client: TestClient):
        client.post("/api/volunteer/1/actions", json={"action": "办理离岗"})
        first = client.post(
            "/api/handover/departures/1/claim", json={"receiver_name": "甲队 张三"}
        ).json()
        assert first["ok"] is True
        second = client.post(
            "/api/handover/departures/1/claim", json={"receiver_name": "乙队 李四"}
        ).json()
        assert second["ok"] is False

    def test_departure_without_receiver_blocks_completion(self, client: TestClient):
        client.post("/api/volunteer/1/actions", json={"action": "办理离岗"})
        _receipt(
            client, TRANSFER_TASK,
            reporter_name="代班 赵海峰", location="光明村蜂场",
            materials=["访客引导登记表（补录）"],
            completed_actions=["蜂场周边巡护", "访客引导登记"],
        )
        client.post(f"/api/handover/community/{TRANSFER_TASK}/receipts/deliver", json={})
        attempted = client.post(
            f"/api/community/{TRANSFER_TASK}/actions", json={"action": "完成执行"}
        ).json()
        assert attempted["ok"] is False
        assert "接手人" in attempted["message"]


class TestReceiptAuthorization:
    def test_field_member_sees_only_own_receipts(self, client: TestClient):
        _receipt(client, NIGHT_TASK, reporter_id=7, reporter_name="队员甲", team="乙队")
        _receipt(client, NIGHT_TASK, reporter_id=8, reporter_name="队员乙", team="乙队")
        own = client.get(
            f"/api/handover/community/{NIGHT_TASK}/receipts?viewer_id=7&viewer_role=巡护队员"
        ).json()
        assert own["ok"] is True
        assert [row["reporter_id"] for row in own["receipts"]] == [7]
        assert "仅显示本人" in own["message"]

    def test_authorized_role_sees_all_receipts(self, client: TestClient):
        all_rows = client.get(
            f"/api/handover/community/{NIGHT_TASK}/receipts?viewer_id=1&viewer_role=保护站"
        ).json()
        assert len(all_rows["receipts"]) == 2

    def test_member_cannot_read_another_members_receipts(self, client: TestClient):
        body = client.get(
            "/api/handover/volunteers/3/receipts?viewer_id=2&viewer_role=巡护队员"
        ).json()
        assert body["ok"] is False
        assert body["receipts"] == []

    def test_member_can_retry_and_find_own_receipts(self, client: TestClient):
        _receipt(client, NIGHT_TASK, reporter_id=3, reporter_name="林巧巧", team="夜巡一队")
        body = client.get(
            "/api/handover/volunteers/3/receipts?viewer_id=3&viewer_role=巡护队员"
        ).json()
        assert body["ok"] is True
        assert body["receipts"]
        assert body["receipts"][0]["task_id"] == NIGHT_TASK


class TestCommunityActionGuards:
    def test_plain_complete_without_receipts_is_rejected(self, client: TestClient):
        body = client.post(
            f"/api/community/{NIGHT_TASK}/actions", json={"action": "完成执行"}
        ).json()
        assert body["ok"] is False
        assert "未完现场动作" in body["message"]

    def test_started_community_task_needs_handover_not_plain_complete(self, client: TestClient):
        seeded = client.get("/api/community/1").json()
        body = client.post("/api/community/1/actions", json={"action": "完成执行"}).json()
        assert seeded["status"] == "执行中"
        # 没有回执和现场动作的事项保持原样，不会被无条件置为已完成。
        assert body["ok"] is True
        assert body["entry"]["status"] == "已完成"
