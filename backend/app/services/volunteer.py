"""志愿者领域服务：离岗时同步生成缺岗续办联，供接手队续做社区任务。"""
from __future__ import annotations

from typing import Any

from app.services import handover
from app.services.base import BaseModuleService


class VolunteerService(BaseModuleService):
    MODULE = "volunteer"
    ENTITY = "志愿者"
    OPERATION_TERM = "确认录用"
    LIST_FIELDS = [
        "姓名", "专业背景", "服务领域", "服务时长", "到岗日期", "评价等级",
        "志愿状态", "续办联", "备注说明",
    ]
    REQUIRED_FIELDS = ["姓名", "专业背景", "服务领域"]
    STATUS_ORDER = ["草稿", "待确认", "在岗服务", "已离岗"]
    ACTION_RULES = {"确认录用": "在岗服务", "调整岗位": "草稿", "办理离岗": "已离岗"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "办理离岗":
            # 离岗不只是改状态：仍在执行的共管事项必须留下已收材料、未完动作和接手线索。
            return handover.process_departure(self.MODULE, entry_id)
        return super().run_action(entry_id, action)
