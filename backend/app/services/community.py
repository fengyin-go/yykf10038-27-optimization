"""社区共管领域服务：在通用状态机之上接入执行交接与一次有效办结。"""
from __future__ import annotations

from typing import Any

from app.services import handover
from app.services.base import BaseModuleService


class CommunityService(BaseModuleService):
    MODULE = "community"
    ENTITY = "共管记录"
    OPERATION_TERM = "确认共识"
    LIST_FIELDS = [
        "社区名称", "共管区域", "共管事项", "参与户数", "协商日期", "达成共识",
        "共管状态", "执行班组", "经办人", "已收材料", "未完动作", "办结回执", "备注说明",
    ]
    REQUIRED_FIELDS = ["社区名称", "共管区域", "共管事项"]
    STATUS_ORDER = ["草稿", "协商中", "已共识", "执行中", "已完成"]
    ACTION_RULES = {"确认共识": "已共识", "调整事项": "协商中", "续办交接": "执行中", "完成执行": "已完成"}
    NEGATIVE_ACTIONS = []

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is not None:
            # 现场动作/材料允许登记时用逗号分隔，统一存成列表供交接核清。
            entry["现场动作"] = handover._string_list(values.get("现场动作"))
            entry["已完成动作"] = handover._string_list(values.get("已完成动作"))
            entry["已收材料"] = handover._string_list(values.get("已收材料"))
        return entry, missing

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "完成执行":
            # 完成执行必须核清现场材料、离岗交接和未完动作，不再是无条件置为已完成。
            return handover.complete_execution(self.MODULE, entry_id)
        if action == "续办交接":
            return self._resume_handover(entry_id)
        return super().run_action(entry_id, action)

    def _resume_handover(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = self.get_entry(entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") == "已完成":
            return None, "该共管事项已办结，无需续办交接"
        slip = handover._active_slip(self.MODULE, entry_id)
        if slip is None:
            return None, "该事项没有待续办的缺岗续办联，可直接安排班组续做"
        if not slip.get("receiver_name"):
            return None, f"缺岗续办联 {slip.get('slip_no')} 尚未领取，请先指定接手人"
        entry["status"] = "执行中"
        entry["pending"] = False
        entry["接手人"] = slip.get("receiver_name")
        entry["续办状态"] = "续办中"
        return entry, (
            f"共管事项已交接给 {slip.get('receiver_name')} 续办，"
            f"待续做：{'、'.join(slip.get('unfinished_actions') or []) or '无'}"
        )
