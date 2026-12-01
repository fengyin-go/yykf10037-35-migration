"""物资调配领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

新旧计量并行时，计量口径明确的调配单走计量核对规则：旧箱单按当时规格
签收，新瓶单先核对可发放量再审批；没有计量口径的单子仍用通用骨架。
"""
from __future__ import annotations

from typing import Any

from app.services import measure
from app.services.base import BaseModuleService
from app.store import store


class MaterialAllocService(BaseModuleService):
    MODULE = "material_alloc"
    ENTITY = "调配单"
    OPERATION_TERM = "审批调配"
    LIST_FIELDS = [
        "物资名称", "调配数量", "计量单位", "来源站点", "目标地点",
        "调配时间", "接收单位", "调配状态", "签收状态", "批次号", "备注说明",
    ]
    REQUIRED_FIELDS = ["物资名称", "调配数量", "来源站点"]
    STATUS_ORDER = ["草稿", "待审批", "运输中", "已签收"]
    ACTION_RULES = {"审批调配": "运输中", "追加调拨": "待审批", "确认签收": "已签收"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        measured = bool(entry.get("计量口径") or entry.get("计量单位"))
        if action == "确认签收" and measured:
            result = measure.confirm_signoff(entry_id)
            if not result.get("ok"):
                return None, str(result.get("message"))
            return entry, str(result.get("message"))
        if action == "审批调配" and entry.get("计量口径") == "新瓶单":
            result = measure.approve_allocation(entry_id)
            if not result.get("ok"):
                return None, str(result.get("message"))
            return entry, str(result.get("message"))
        return super().run_action(entry_id, action)
