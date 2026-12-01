"""物资储备领域服务：在通用骨架之上接入计量迁移。

「迁移计量」不改站点状态，只把旧数量换算成新计量并记一条迁移台账；
重复执行只回原台账，不会重复累加库存。
"""
from __future__ import annotations

from typing import Any

from app.services import measure
from app.services.base import BaseModuleService
from app.store import store


class SupplyStationService(BaseModuleService):
    MODULE = "supply_station"
    ENTITY = "储备站"
    OPERATION_TERM = "审批启用"
    LIST_FIELDS = [
        "站点名称", "站点位置", "物资品类", "现存数量", "计量单位",
        "默认包装规格", "规格迁移状态", "管理人员", "启用日期", "站点状态", "备注说明",
    ]
    REQUIRED_FIELDS = ["站点名称", "站点位置", "物资品类"]
    STATUS_ORDER = ["草稿", "待审批", "已启用", "已封存"]
    ACTION_RULES = {"审批启用": "已启用", "物资盘点": "草稿", "关闭封存": "已封存"}
    NEGATIVE_ACTIONS = []

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if action == "迁移计量":
            result = measure.migrate_station(entry_id)
            if not result.get("ok"):
                return None, str(result.get("message"))
            return entry, str(result.get("message"))
        return super().run_action(entry_id, action)
