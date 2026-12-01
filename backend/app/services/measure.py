"""计量核对领域：把只存一个数的旧库存字段迁移到可区分箱/瓶的包装规格。

新旧计量并行时的几条硬规则（全部在这里收口，路由层不做业务判断）：

1. 旧字段换算不了（站点或物资规格未确认）时，保留原数量并标记「待核」，
   这类存量不进入新计量的可发放量。
2. 同一站点只保留一条迁移台账；反复点迁移 / 重试迁移只回原记录，
   库存不会因此重复累加。
3. 已确认的旧调配、旧签收按开单/签收当时的规格快照办理；回查时看到的是
   原箱数和实际确认经办人，后续新包装规格不得改写这些历史值。
4. 规格备案只确认规格并换算当前旧数量，不额外增加瓶数；同一站点同一批次
   重复备案直接判重，不会把同一批物资重复算进可用量。
5. 可发放量 = 已迁移的新计量现存量 - 尚未签收的有效承诺。
   已签收的历史调配在迁移时从旧字段换算结果里扣一次，不再二次扣减。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

UNIT_BOX = "箱"
UNIT_BOTTLE = "瓶"

MIGRATED = "已迁移"
PENDING = "待核"
UNMIGRATED = "未迁移"
LEGACY = "旧口径"
SIGNED = "已签收"


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _station(station_id: int) -> dict[str, Any] | None:
    return store.find("supply_station", station_id)


def _spec_per_box(record: dict[str, Any] | None) -> int:
    """从规格记录里取出每箱瓶数；取不到返回 0。"""
    if not record:
        return 0
    per = _int(record.get("每箱数量", 0))
    if per > 0:
        return per
    raw = str(record.get("规格") or "")
    # 兼容「6瓶/箱」这种文本写法。
    digits = "".join(ch for ch in raw.split("瓶")[0] if ch.isdigit())
    return _int(digits, 0)


def _confirmed_specs(station: dict[str, Any]) -> list[dict[str, Any]]:
    specs = station.get("包装规格") or []
    if not isinstance(specs, list):
        return []
    return [
        spec for spec in specs
        if isinstance(spec, dict) and _spec_per_box(spec) > 0
        and spec.get("确认状态") not in (PENDING, "未确认")
    ]


def _default_spec(station: dict[str, Any]) -> dict[str, Any] | None:
    specs = _confirmed_specs(station)
    default_name = station.get("默认包装规格")
    for spec in specs:
        if spec.get("规格") == default_name:
            return spec
    return specs[-1] if specs else None


def _effective_spec(station_id: int, station: dict[str, Any]) -> dict[str, Any] | None:
    """站点当前用于换算存量的规格。

    已迁移过的站点以迁移台账上的规格为准：后来补备案的另一套规格只能
    用于之后的新批次，不能再拿它去重算已经折算过的旧存量。
    """
    record = _migration_record(station_id)
    if record is not None and record.get("迁移状态") == MIGRATED:
        ledger_spec = {"规格": record.get("规格"), "每箱数量": record.get("每箱数量")}
        if _spec_per_box(ledger_spec) > 0:
            return ledger_spec
    return _default_spec(station)


def _migration_record(station_id: int) -> dict[str, Any] | None:
    for record in store.aux_rows("measure_migration"):
        if _int(record.get("站点ID")) == station_id:
            return record
    return None


def _filing_records(station_id: int) -> list[dict[str, Any]]:
    return [
        record for record in store.aux_rows("measure_filing")
        if _int(record.get("站点ID")) == station_id
    ]


def _next_aux_id(table: str) -> int:
    rows = store.aux_rows(table)
    return max((_int(row.get("id", 0)) for row in rows), default=0) + 1


def _find_station_by_name(name: str | None) -> dict[str, Any] | None:
    if not name:
        return None
    for station in store.rows("supply_station"):
        if station.get("站点名称") == name:
            return station
    return None


def _allocation_bottles(alloc: dict[str, Any], station: dict[str, Any] | None = None) -> int | None:
    """把一张调配单换算成瓶数；换算不了返回 None（由调用方标待核）。"""
    qty = _int(alloc.get("调配数量", 0))
    unit = str(alloc.get("计量单位") or "")
    if unit == UNIT_BOTTLE:
        return qty
    if unit == UNIT_BOX:
        snapshot = alloc.get("包装规格快照")
        per = _spec_per_box({"规格": snapshot} if snapshot else None)
        if per <= 0 and station is not None:
            per = _spec_per_box(_default_spec(station))
        return qty * per if per > 0 else None
    snapshot = alloc.get("包装规格快照")
    per = _spec_per_box({"规格": snapshot} if snapshot else None)
    return qty * per if per > 0 else None


def _attribution(alloc: dict[str, Any], station: dict[str, Any] | None) -> list[dict[str, Any]]:
    """调配单的站点归属：优先用审批时落下的来源分配，否则归到 supply_station_id。"""
    sources = alloc.get("来源分配")
    if isinstance(sources, list) and sources:
        result = []
        for item in sources:
            target = _find_station_by_name(item.get("站点"))
            result.append({
                "站点ID": _int(target.get("id", 0)) if target else 0,
                "站点": item.get("站点"),
                "瓶数": _int(item.get("建议取用瓶数", 0)),
            })
        return result
    station_id = _int(alloc.get("supply_station_id", 0))
    return [{
        "站点ID": station_id,
        "站点": station.get("站点名称") if station else alloc.get("来源站点"),
        "瓶数": _allocation_bottles(alloc, station),
    }]


def _commitment_detail(
    station_id: int,
    exclude_alloc_id: int | None = None,
) -> list[dict[str, Any]]:
    """该站尚未签收的有效承诺（运输中），按实际归属分摊到站点。

    exclude_alloc_id 用于核对某张申请本身时不把它自己的承诺重复扣掉。
    """
    details = []
    for alloc in store.rows("material_alloc"):
        if alloc.get("status") != "运输中" or alloc.get("签收状态") == SIGNED:
            continue
        if exclude_alloc_id is not None and _int(alloc.get("id")) == exclude_alloc_id:
            continue
        station = _station(_int(alloc.get("supply_station_id", 0)))
        for share in _attribution(alloc, station):
            if _int(share.get("站点ID")) != station_id:
                continue
            bottles = share.get("瓶数")
            details.append({
                "id": alloc.get("id"),
                "批次号": alloc.get("批次号"),
                "调配数量": alloc.get("调配数量"),
                "计量单位": alloc.get("计量单位"),
                "包装规格快照": alloc.get("包装规格快照"),
                "承诺瓶数": bottles,
                "调配状态": alloc.get("status"),
                "签收状态": alloc.get("签收状态") or "签收中",
            })
    return details


def _returnable_bottles(alloc: dict[str, Any], station: dict[str, Any] | None) -> int | None:
    """历史旧签收能退回原有量的瓶数。

    旧调拨从旧字段里出库时，按当时规格把箱折成瓶。新规格备案后若仍按
    新规格去扣历史箱数，就会把同一批物资算成不同的瓶数（10箱×6=60 与
    10箱×12=120 的差额即是重复计算）。这里按快照还原当时口径。
    """
    unit = str(alloc.get("计量单位") or "")
    if alloc.get("计量口径") == "新瓶单" or unit == UNIT_BOTTLE:
        return 0
    if unit == UNIT_BOX:
        per = _spec_per_box({"规格": alloc.get("包装规格快照")}
                            if alloc.get("包装规格快照") else None)
        if per <= 0:
            return None
        return _int(alloc.get("原箱数", alloc.get("调配数量", 0))) * per
    return None


def _approval_usage(station_id: int) -> dict[str, Any]:
    """同站历史审批用量：按开单/签收当时规格换算，不受后续新规格改写。"""
    rows = []
    total = 0
    for alloc in store.rows("material_alloc"):
        if alloc.get("status") not in ("运输中", SIGNED):
            continue
        station = _station(_int(alloc.get("supply_station_id", 0)))
        shares = _attribution(alloc, station)
        if not any(_int(share.get("站点ID")) == station_id for share in shares):
            continue
        if alloc.get("计量口径") == "新瓶单" or alloc.get("计量单位") == UNIT_BOTTLE:
            bottles = sum(_int(share.get("瓶数", 0)) for share in shares
                          if _int(share.get("站点ID")) == station_id)
        else:
            bottles = _returnable_bottles(alloc, station) or 0
        rows.append({
            "id": alloc.get("id"),
            "批次号": alloc.get("批次号"),
            "原箱数": alloc.get("原箱数"),
            "调配数量": alloc.get("调配数量"),
            "计量单位": alloc.get("计量单位"),
            "包装规格快照": alloc.get("包装规格快照"),
            "换算瓶数": bottles,
            "调配状态": alloc.get("status"),
            "签收状态": alloc.get("签收状态"),
            "确认经办人": alloc.get("确认经办人"),
        })
        total += bottles
    return {"合计瓶数": total, "明细": rows}


# ---------------------------------------------------------------------------
# 迁移与备案
# ---------------------------------------------------------------------------

def migrate_station(station_id: int, operator: str = "物资中心值班员") -> dict[str, Any]:
    """把站点旧数量迁移到新计量；同一站点只记一条台账，重复迁移不重复记账。"""
    station = _station(station_id)
    if station is None:
        return {"ok": False, "message": f"储备站 {station_id} 不存在或已归档"}
    if not station.get("计量单位"):
        return {
            "ok": False,
            "message": f"{station.get('站点名称')}尚未配置新计量单位，仍沿用旧数量字段",
        }

    spec = _effective_spec(station_id, station)
    per_box = _spec_per_box(spec)
    legacy_qty = _int(station.get("现存数量", 0))

    # 旧数量是迁移时点的账面存量：种子里的历史旧签收早已包含在这个数字里，
    # 不能再扣一次。只扣迁移前后通过本流程新签收、由台账累计下来的瓶数。
    record = _migration_record(station_id)
    already_deducted = _int(record.get("已签收扣减瓶数", 0)) if record else 0
    historical_deductions = (record.get("历史签收扣减明细") or []) if record else []

    if spec is None or per_box <= 0:
        if record is not None and record.get("迁移状态") == MIGRATED:
            # 已迁移过的站点再次换算不了，沿用上一次已确认的换算结果。
            return {
                "ok": True,
                "重复迁移": True,
                "迁移状态": MIGRATED,
                "站点": station.get("站点名称"),
                "原数量": legacy_qty,
                "计量单位": station.get("计量单位"),
                "换算瓶数": record.get("换算瓶数"),
                "可发放量": station_available(station_id)["可发放量"],
                "计入可发放": True,
                "message": "该站点已有迁移记录，沿用上次已确认的换算结果",
                "迁移记录": record,
            }
        station["规格迁移状态"] = PENDING
        station["新版现存数量"] = None
        station["规格迁移次数"] = 1
        if record is None:
            record = {
                "id": _next_aux_id("measure_migration"),
                "站点ID": station_id,
                "站点名称": station.get("站点名称"),
                "原数量": legacy_qty,
                "计量单位": station.get("计量单位"),
                "规格": None,
                "每箱数量": None,
                "换算瓶数": None,
                "迁移状态": PENDING,
                "经办人": operator,
                "迁移时间": _now(),
                "重复迁移次数": 0,
                "已签收扣减瓶数": 0,
            }
            store.aux_rows("measure_migration").append(record)
        else:
            record["迁移状态"] = PENDING
            record["换算瓶数"] = None
        return {
            "ok": True,
            "重复迁移": False,
            "迁移状态": PENDING,
            "站点": station.get("站点名称"),
            "原数量": legacy_qty,
            "计量单位": station.get("计量单位"),
            "换算瓶数": None,
            "折算规则": "站点或物资包装规格未确认，旧字段无法换算",
            "可发放量": 0,
            "计入可发放": False,
            "message": "旧字段换算不了：保留原数量并标记待核，不进入可发放量",
            "迁移记录": record,
        }

    migrated_bottles = max(0, legacy_qty * per_box - already_deducted)

    prior_status = record.get("迁移状态") if record else None
    repeated = prior_status == MIGRATED
    if repeated:
        # 同一站点已经按某个规格迁移过：再次迁移不再按当前规格重算，
        # 否则 60 瓶会被重算成 120 瓶，同一批库存就被算了两遍。
        if _int(record.get("换算瓶数", -1)) != migrated_bottles:
            migrated_bottles = _int(record.get("换算瓶数", 0))
        station["新版现存数量"] = migrated_bottles
        station["规格迁移状态"] = MIGRATED
        station["规格迁移次数"] = 1
        record["重复迁移次数"] = _int(record.get("重复迁移次数", 0)) + 1
        return {
            "ok": True,
            "重复迁移": True,
            "迁移状态": MIGRATED,
            "站点": station.get("站点名称"),
            "原数量": legacy_qty,
            "计量单位": station.get("计量单位"),
            "规格": record.get("规格"),
            "每箱数量": record.get("每箱数量"),
            "已签收扣减瓶数": already_deducted,
            "换算瓶数": migrated_bottles,
            "新版现存数量": migrated_bottles,
            "可发放量": station_available(station_id)["可发放量"],
            "计入可发放": True,
            "message": "重复迁移只记一次，沿用首次迁移的换算结果，库存未重复累加",
            "迁移记录": record,
        }

    station["新版现存数量"] = migrated_bottles
    station["规格迁移状态"] = MIGRATED
    station["规格迁移次数"] = 1

    if record is None:
        record = {
            "id": _next_aux_id("measure_migration"),
            "站点ID": station_id,
            "站点名称": station.get("站点名称"),
            "原数量": legacy_qty,
            "计量单位": station.get("计量单位"),
            "规格": spec.get("规格"),
            "每箱数量": per_box,
            "换算瓶数": migrated_bottles,
            "迁移状态": MIGRATED,
            "经办人": operator,
            "迁移时间": _now(),
            "重复迁移次数": 0,
            "已签收扣减瓶数": already_deducted,
        }
        store.aux_rows("measure_migration").append(record)
    else:
        record.update({
            "迁移状态": MIGRATED,
            "规格": spec.get("规格"),
            "每箱数量": per_box,
            "换算瓶数": migrated_bottles,
        })
        if repeated:
            record["重复迁移次数"] = _int(record.get("重复迁移次数", 0)) + 1
    record["已签收扣减瓶数"] = already_deducted
    record["历史签收扣减明细"] = historical_deductions

    return {
        "ok": True,
        "重复迁移": repeated,
        "迁移状态": MIGRATED,
        "站点": station.get("站点名称"),
        "原数量": legacy_qty,
        "计量单位": station.get("计量单位"),
        "规格": spec.get("规格"),
        "每箱数量": per_box,
        "已签收扣减瓶数": already_deducted,
        "换算瓶数": migrated_bottles,
        "新版现存数量": migrated_bottles,
        "可发放量": station_available(station_id)["可发放量"],
        "计入可发放": True,
        "message": (
            "重复迁移只记一次，库存未重复累加" if repeated
            else "补充规格后完成迁移，沿用原台账" if prior_status == PENDING
            else "迁移完成"
        ),
        "迁移记录": record,
    }


def file_spec(
    station_id: int,
    spec: str,
    per_box: int,
    batch: str | None = None,
    operator: str = "物资中心值班员",
) -> dict[str, Any]:
    """备案站点包装规格：只确认规格并换算当前旧数量，不额外增加瓶数。"""
    station = _station(station_id)
    if station is None:
        return {"ok": False, "message": f"储备站 {station_id} 不存在或已归档"}
    if not str(spec).strip() or _int(per_box) <= 0:
        return {"ok": False, "message": "包装规格和每箱数量必须为正数"}

    normalized_spec = str(spec).strip()
    for item in _filing_records(station_id):
        if item.get("规格") == normalized_spec and (batch is None or item.get("批次") == batch):
            return {
                "ok": True,
                "是否重复": True,
                "计入瓶数": 0,
                "message": "同一站点同一批次规格已备案，不重复计入可用量",
                "备案记录": item,
            }

    filing = {
        "id": _next_aux_id("measure_filing"),
        "站点ID": station_id,
        "站点名称": station.get("站点名称"),
        "物资名称": station.get("物资品类"),
        "规格": normalized_spec,
        "每箱数量": _int(per_box),
        "批次": batch,
        "经办人": operator,
        "备案时间": _now(),
        # 备案是规格确认动作，不是新入库，因此本身不计瓶数。
        "计入瓶数": 0,
    }
    store.aux_rows("measure_filing").append(filing)

    specs = station.get("包装规格")
    if not isinstance(specs, list):
        specs = []
        station["包装规格"] = specs
    if not any(isinstance(item, dict) and item.get("规格") == normalized_spec for item in specs):
        specs.append({
            "规格": normalized_spec,
            "每箱数量": _int(per_box),
            "确认状态": "已确认",
            "来源": "新规格备案",
            "批次": batch,
            "备案时间": filing["备案时间"],
        })
    station["默认包装规格"] = normalized_spec
    station["物资规格确认状态"] = "已确认"
    station["规格来源"] = "新规格备案"

    # 补上规格后重新换算；复用原迁移台账，不会新增一条，也不重复加库存。
    migration = migrate_station(station_id, operator=operator)
    filing["换算结果"] = {
        "迁移状态": migration.get("迁移状态"),
        "原数量": migration.get("原数量"),
        "每箱数量": migration.get("每箱数量"),
        "换算瓶数": migration.get("换算瓶数"),
        "计入可发放": migration.get("计入可发放"),
    }
    return {
        "ok": True,
        "是否重复": False,
        "计入瓶数": 0,
        "message": f"{station.get('站点名称')}规格已备案并换算，备案不额外增加瓶数",
        "备案记录": filing,
        "迁移记录": migration.get("迁移记录"),
        "站点": station,
    }


# ---------------------------------------------------------------------------
# 可发放量与执行条件
# ---------------------------------------------------------------------------

def station_available(
    station_id: int,
    exclude_alloc_id: int | None = None,
) -> dict[str, Any]:
    station = _station(station_id)
    if station is None:
        return {"站点ID": station_id, "站点": None, "可发放量": 0,
                "计入可发放": False, "迁移状态": UNMIGRATED, "待核说明": "站点不存在"}

    legacy_qty = _int(station.get("现存数量", 0))
    unit = station.get("计量单位")
    spec = _effective_spec(station_id, station)
    per_box = _spec_per_box(spec)
    record = _migration_record(station_id)
    migrated_bottles = station.get("新版现存数量")

    if not unit:
        determined = False
        status = LEGACY
        reason = "该站点尚未启用新计量，沿用旧数量字段，不纳入新计量可发放量"
        migrated_bottles = None
    elif spec is None or per_box <= 0:
        determined = False
        status = PENDING
        reason = "站点或物资包装规格未确认，旧字段无法换算，保留原数量待核"
        migrated_bottles = None
    elif record is None or record.get("迁移状态") != MIGRATED or migrated_bottles is None:
        determined = False
        status = UNMIGRATED
        reason = "站点尚未迁移，旧字段还没有换算成新计量"
        migrated_bottles = None
    else:
        determined = True
        status = MIGRATED
        reason = ""

    commitments = _commitment_detail(
        station_id, exclude_alloc_id=exclude_alloc_id) if determined else []
    commitment_total = sum(_int(item.get("承诺瓶数", 0)) for item in commitments)
    available = max(0, _int(migrated_bottles) - commitment_total) if determined else 0

    return {
        "站点ID": station_id,
        "站点": station.get("站点名称"),
        "物资名称": station.get("物资品类"),
        "原箱数": legacy_qty,
        "原数量": legacy_qty,
        "计量单位": unit or UNIT_BOX,
        "已确认包装规格": _confirmed_specs(station),
        "默认包装规格": spec.get("规格") if spec else None,
        "每箱数量": per_box or None,
        "规格确认状态": "已确认" if spec else PENDING,
        "迁移状态": status,
        "新版现存数量": migrated_bottles,
        "有效承诺": commitments,
        "承诺瓶数合计": commitment_total,
        "可发放量": available,
        "计入可发放": determined,
        "待核说明": reason,
        "迁移次数": station.get("规格迁移次数", 0),
        "迁移记录": record,
    }


def available_quantity(
    material_name: str = "饮用水",
    station_id: int | None = None,
    exclude_alloc_id: int | None = None,
) -> dict[str, Any]:
    """汇总新计量可发放量。只统计站点和物资规格都已确定的存量。"""
    stations = []
    for station in store.rows("supply_station"):
        sid = _int(station.get("id", 0))
        if station_id is not None and sid != station_id:
            continue
        if material_name and material_name not in str(station.get("物资品类", "")):
            continue
        if not station.get("计量单位"):
            continue
        stations.append(station_available(sid, exclude_alloc_id=exclude_alloc_id))

    total = sum(item["可发放量"] for item in stations)
    unsigned = [
        {"站点": item["站点"], "原数量": item["原数量"],
         "计量单位": item["计量单位"], "待核说明": item["待核说明"]}
        for item in stations if not item["计入可发放"]
    ]
    return {
        "物资名称": material_name,
        "可用储量": total,
        "可发放量": total,
        "站点明细": stations,
        "待核站点": unsigned,
    }


def request_execution(alloc_id: int) -> dict[str, Any]:
    """核对一张新瓶单何时可执行，并给出两站换算与建议来源。"""
    alloc = store.find("material_alloc", alloc_id)
    if alloc is None:
        return {"ok": False, "message": f"调配单 {alloc_id} 不存在或已归档"}

    requested = _int(alloc.get("调配数量", 0))
    material = str(alloc.get("物资名称") or "饮用水")
    pinned_id = _int(alloc.get("supply_station_id", 0)) or None
    pinned_name = alloc.get("来源站点") if pinned_id else None
    # 核对这张申请本身能否执行时，只扣其他已审批的承诺，不把它自己算进去。
    summary = available_quantity(material, None, exclude_alloc_id=alloc_id)
    if pinned_name:
        summary["站点明细"] = [
            item for item in summary["站点明细"]
            if item["站点"] == pinned_name or item["站点ID"] == pinned_id
        ] or summary["站点明细"]

    available = sum(item["可发放量"] for item in summary["站点明细"])
    sufficient = available >= requested

    sources: list[dict[str, Any]] = []
    remaining = requested
    for item in summary["站点明细"]:
        if not item["计入可发放"] or item["可发放量"] <= 0:
            continue
        take = min(remaining, item["可发放量"])
        sources.append({
            "站点": item["站点"],
            "原箱数": item["原箱数"],
            "每箱数量": item["每箱数量"],
            "换算瓶数": item["新版现存数量"],
            "承诺瓶数": item["承诺瓶数合计"],
            "可发放量": item["可发放量"],
            "建议取用瓶数": take,
        })
        remaining -= take
        if remaining <= 0:
            break

    pending_names = [item["站点"] for item in summary["待核站点"]]
    if sufficient:
        condition = "当前可执行"
        executable_at = "现在"
    else:
        condition = "待待核站点完成规格备案与迁移后执行"
        executable_at = f"待{('、'.join(pending_names) or '相关站点')}完成计量迁移与规格确认"

    return {
        "ok": True,
        "调配单": alloc_id,
        "物资名称": material,
        "申请瓶数": requested,
        "可用储量": available,
        "是否充足": sufficient,
        "短缺数量": max(0, requested - available),
        "建议来源": sources,
        "待核站点": summary["待核站点"],
        "站点换算": [
            {
                "站点": item["站点"],
                "原箱数": item["原箱数"],
                "每箱数量": item["每箱数量"],
                "换算瓶数": item["新版现存数量"],
                "承诺瓶数": item["承诺瓶数合计"],
                "可发放量": item["可发放量"],
                "计入可发放": item["计入可发放"],
            }
            for item in summary["站点明细"]
        ],
        "执行条件": condition,
        "可执行时间": executable_at,
        "当前状态": alloc.get("status"),
    }


# ---------------------------------------------------------------------------
# 签收、审批与交接（计量核对联）
# ---------------------------------------------------------------------------

def _record_action(alloc: dict[str, Any], action: str, operator: str, detail: str) -> None:
    logs = alloc.get("审批记录")
    if not isinstance(logs, list):
        logs = []
        alloc["审批记录"] = logs
    logs.append({"动作": action, "经办人": operator, "时间": _now(), "说明": detail})


def confirm_signoff(
    alloc_id: int,
    operator: str = "调配班值班员",
    remark: str | None = None,
) -> dict[str, Any]:
    """确认旧箱单签收：按当时规格快照记账，回查保留原箱数和实际经办人。"""
    alloc = store.find("material_alloc", alloc_id)
    if alloc is None:
        return {"ok": False, "message": f"调配单 {alloc_id} 不存在或已归档"}
    if alloc.get("status") == SIGNED or alloc.get("签收状态") == SIGNED:
        return {
            "ok": True,
            "重复签收": True,
            "message": "该调配单已签收，不重复扣减库存",
            "调配单": alloc,
        }

    station = _station(_int(alloc.get("supply_station_id", 0)))
    snapshot = alloc.get("包装规格快照")
    if snapshot is None and station is not None:
        # 只回填开单当时就该用的规格；已迁移站点取台账规格，避免回填成后来才到的规格。
        spec = _effective_spec(_int(station.get("id", 0)), station)
        snapshot = spec.get("规格") if spec else None
    # 历史值只读：原箱数和开单时的规格快照，不因站点后来备案的新规格而改写。
    original_boxes = alloc.get("原箱数")
    if original_boxes is None and alloc.get("计量单位") == UNIT_BOX:
        original_boxes = alloc.get("调配数量")
    bottles = _allocation_bottles(alloc, station)

    alloc["确认经办人"] = operator
    alloc["确认时规格"] = snapshot
    alloc["确认瓶数"] = bottles
    alloc["签收时间"] = _now()
    alloc["签收状态"] = SIGNED
    alloc["status"] = SIGNED
    alloc["pending"] = False
    alloc["调配状态"] = SIGNED
    if remark:
        alloc["签收备注"] = remark
    _record_action(alloc, "确认签收", operator,
                   f"原箱数{original_boxes}，按当时规格{snapshot or '未记录'}办理")

    # 已迁移的站点从新版现存量扣减；尚未迁移的站点把扣减累计到迁移台账，
    # 等迁移时一次性从换算结果里扣掉，保证同一批物资只扣一次。
    for share in _attribution(alloc, station):
        sid = _int(share.get("站点ID"))
        share_bottles = _int(share.get("瓶数", 0))
        if not sid or share_bottles <= 0:
            continue
        target = _station(sid)
        if target is None or not target.get("计量单位"):
            continue
        record = _migration_record(sid)
        if record is None:
            # 签收发生在迁移之前：先立一条未迁移台账，把扣减留给迁移时结算。
            record = {
                "id": _next_aux_id("measure_migration"),
                "站点ID": sid,
                "站点名称": target.get("站点名称"),
                "原数量": _int(target.get("现存数量", 0)),
                "计量单位": target.get("计量单位"),
                "规格": None,
                "每箱数量": None,
                "换算瓶数": None,
                "迁移状态": UNMIGRATED,
                "经办人": operator,
                "迁移时间": _now(),
                "重复迁移次数": 0,
                "已签收扣减瓶数": 0,
            }
            store.aux_rows("measure_migration").append(record)
        record["已签收扣减瓶数"] = _int(record.get("已签收扣减瓶数", 0)) + share_bottles
        if target.get("新版现存数量") is not None:
            target["新版现存数量"] = max(0, _int(target["新版现存数量"]) - share_bottles)

    return {
        "ok": True,
        "重复签收": False,
        "message": f"旧箱单已按当时规格{snapshot or '未记录'}签收",
        "调配单": alloc,
        "原箱数": original_boxes,
        "当时规格": snapshot,
        "确认经办人": operator,
        "确认瓶数": bottles,
        "签收状态": alloc.get("签收状态"),
    }


def approve_allocation(
    alloc_id: int,
    operator: str = "调配班值班员",
    remark: str | None = None,
) -> dict[str, Any]:
    """审批新瓶单：先核对新计量可发放量，再登记有效承诺和来源站点。"""
    alloc = store.find("material_alloc", alloc_id)
    if alloc is None:
        return {"ok": False, "message": f"调配单 {alloc_id} 不存在或已归档"}
    if alloc.get("status") in ("运输中", SIGNED):
        return {
            "ok": True,
            "重复审批": True,
            "message": "该调配单已审批，不重复占用可发放量",
            "调配单": alloc,
        }

    requested = _int(alloc.get("调配数量", 0))
    execution = request_execution(alloc_id)

    if not execution.get("是否充足"):
        return {
            "ok": False,
            "message": (
                f"可发放量不足：申请{requested}瓶，可用{execution.get('可用储量', 0)}瓶，"
                f"短缺{execution.get('短缺数量', 0)}瓶，待待核站点规格确认后再审批"
            ),
            "缺口": execution.get("短缺数量"),
            "待核站点": execution.get("待核站点"),
            "执行条件": execution.get("执行条件"),
            "调配单": alloc,
        }

    source_detail = execution.get("建议来源") or []
    if source_detail:
        alloc["来源分配"] = source_detail
        alloc["来源站点"] = "、".join(
            f"{item['站点']}（{item['建议取用瓶数']}瓶）" for item in source_detail
        )
        if len(source_detail) == 1:
            target = _find_station_by_name(source_detail[0]["站点"])
            if target is not None:
                alloc["supply_station_id"] = target.get("id")

    alloc["status"] = "运输中"
    alloc["调配状态"] = "运输中"
    alloc["pending"] = False
    alloc["签收状态"] = "未签收"
    alloc["审批经办人"] = operator
    alloc["审批时间"] = _now()
    _record_action(alloc, "审批调配", operator,
                   f"核对计量后可发放量{execution.get('可用储量')}瓶，批准{requested}瓶")

    return {
        "ok": True,
        "重复审批": False,
        "message": "审批通过，已登记为有效承诺",
        "调配单": alloc,
        "申请瓶数": requested,
        "审批时可发放量": execution.get("可用储量"),
        "来源分配": alloc.get("来源分配"),
    }


# ---------------------------------------------------------------------------
# 计量核对联：旧箱单签收 + 新瓶单审批在同一联单上办理
# ---------------------------------------------------------------------------

def _slips() -> list[dict[str, Any]]:
    return store.aux_rows("measure_reconcile")


def ensure_reconcile_slip() -> dict[str, Any]:
    for slip in _slips():
        if _int(slip.get("旧箱单")) == 5 and _int(slip.get("新瓶单")) == 6:
            return slip
    slip = {
        "id": _next_aux_id("measure_reconcile"),
        "编号": "JLH-20261201-01",
        "物资名称": "饮用水",
        "旧箱单": 5,
        "新瓶单": 6,
        "站点": ["甲站", "乙站"],
        "状态": "交接核对中",
        "交接记录": [],
        "签收记录": [],
        "审批记录": [],
        "备注": "旧箱单签收与新瓶单审批共用一张核对联",
    }
    _slips().append(slip)
    return slip


def listing_slips() -> list[dict[str, Any]]:
    """核对联列表；首次访问时补上演示用的旧箱单/新瓶单核对联。"""
    if not _slips():
        ensure_reconcile_slip()
    return _slips()


def get_reconcile_slip(slip_id: int) -> dict[str, Any] | None:
    listing_slips()
    for slip in _slips():
        if _int(slip.get("id")) == slip_id:
            return slip
    return None


def reconcile_slip_detail(slip_id: int) -> dict[str, Any] | None:
    slip = get_reconcile_slip(slip_id)
    if slip is None:
        return None
    old_alloc = store.find("material_alloc", _int(slip.get("旧箱单", 0)))
    new_alloc = store.find("material_alloc", _int(slip.get("新瓶单", 0)))
    measures = [
        station_available(_int(station.get("id")))
        for station in store.rows("supply_station")
        if station.get("站点名称") in (slip.get("站点") or [])
    ]
    commitments = [commitment for measure in measures
                   for commitment in measure.get("有效承诺", [])]
    return {
        **slip,
        "旧箱单详情": old_alloc,
        "新瓶单详情": new_alloc,
        "站点计量": measures,
        "可发放量": sum(item.get("可发放量", 0) for item in measures),
        "有效承诺": commitments,
        "有效承诺瓶数": sum(_int(item.get("承诺瓶数", 0)) for item in commitments),
        "新瓶单执行核对": request_execution(_int(slip.get("新瓶单", 0))) if new_alloc else None,
    }


def confirm_slip_signoff(
    slip_id: int,
    operator: str = "调配班值班员",
    remark: str | None = None,
) -> dict[str, Any]:
    slip = get_reconcile_slip(slip_id)
    if slip is None:
        return {"ok": False, "message": f"计量核对联 {slip_id} 不存在"}
    result = confirm_signoff(_int(slip.get("旧箱单", 0)), operator=operator, remark=remark)
    if result.get("ok") and not result.get("重复签收"):
        record = {
            "动作": "旧箱单签收",
            "调配单": slip.get("旧箱单"),
            "经办人": operator,
            "原箱数": result.get("原箱数"),
            "当时规格": result.get("当时规格"),
            "确认瓶数": result.get("确认瓶数"),
            "时间": _now(),
        }
        slip.setdefault("签收记录", []).append(record)
        result["核对联记录"] = record
    return result


def approve_slip_request(
    slip_id: int,
    operator: str = "调配班值班员",
    remark: str | None = None,
) -> dict[str, Any]:
    slip = get_reconcile_slip(slip_id)
    if slip is None:
        return {"ok": False, "message": f"计量核对联 {slip_id} 不存在"}
    result = approve_allocation(_int(slip.get("新瓶单", 0)), operator=operator, remark=remark)
    if result.get("ok") and not result.get("重复审批"):
        slip.setdefault("审批记录", []).append({
            "动作": "新瓶单审批",
            "调配单": slip.get("新瓶单"),
            "经办人": operator,
            "可用储量": result.get("审批时可发放量"),
            "来源分配": result.get("来源分配"),
            "时间": _now(),
        })
    return result


def confirm_handover(
    slip_id: int,
    operator: str = "调配班值班员",
    remark: str | None = None,
) -> dict[str, Any]:
    """交接确认：把当前未签收的调配承诺继续确认为有效，不重复占用库存。"""
    slip = get_reconcile_slip(slip_id)
    if slip is None:
        return {"ok": False, "message": f"计量核对联 {slip_id} 不存在"}
    detail = reconcile_slip_detail(slip_id)
    commitments = detail.get("有效承诺", [])
    record = {
        "动作": "交接确认",
        "经办人": operator,
        "有效承诺": commitments,
        "有效承诺瓶数": detail.get("有效承诺瓶数", 0),
        "时间": _now(),
        "说明": remark or "交接中继续确认有效承诺，存量不重复计入",
    }
    slip.setdefault("交接记录", []).append(record)
    slip["状态"] = "交接已确认"
    slip["最后交接人"] = operator
    return {
        "ok": True,
        "message": "交接确认完成，有效承诺继续沿用",
        "交接记录": record,
        "核对联": slip,
    }


# ---------------------------------------------------------------------------
# 回查详情
# ---------------------------------------------------------------------------

def station_detail(station_id: int) -> dict[str, Any] | None:
    station = _station(station_id)
    if station is None:
        return None
    measure = station_available(station_id)
    allocations = [
        alloc for alloc in store.rows("material_alloc")
        if any(
            _int(share.get("站点ID")) == station_id
            for share in _attribution(
                alloc, _station(_int(alloc.get("supply_station_id", 0)))
            )
        )
    ]

    signed = [
        {
            "id": alloc.get("id"),
            "批次号": alloc.get("批次号"),
            "原箱数": alloc.get("原箱数"),
            "调配数量": alloc.get("调配数量"),
            "计量单位": alloc.get("计量单位"),
            "包装规格快照": alloc.get("包装规格快照"),
            "确认时规格": alloc.get("确认时规格"),
            "确认瓶数": alloc.get("确认瓶数"),
            "确认经办人": alloc.get("确认经办人"),
            "签收时间": alloc.get("签收时间"),
            "签收状态": alloc.get("签收状态"),
            "status": alloc.get("status"),
        }
        for alloc in allocations
        if alloc.get("签收状态") == SIGNED or alloc.get("status") == SIGNED
    ]
    signing = [
        {
            "id": alloc.get("id"),
            "批次号": alloc.get("批次号"),
            "原箱数": alloc.get("原箱数"),
            "调配数量": alloc.get("调配数量"),
            "计量单位": alloc.get("计量单位"),
            "包装规格快照": alloc.get("包装规格快照"),
            "签收状态": alloc.get("签收状态") or "签收中",
            "status": alloc.get("status"),
        }
        for alloc in allocations
        if alloc.get("status") == "运输中" and alloc.get("签收状态") != SIGNED
    ]
    return {
        "站点": station,
        "站点ID": station_id,
        "物资名称": station.get("物资品类"),
        "计量状态": measure.get("迁移状态"),
        "原箱数": measure.get("原箱数"),
        "当时箱数": measure.get("原箱数"),
        "已确认包装规格": measure.get("已确认包装规格"),
        "默认包装规格": measure.get("默认包装规格"),
        "每箱数量": measure.get("每箱数量"),
        "新版现存数量": measure.get("新版现存数量"),
        "有效承诺瓶数": measure.get("承诺瓶数合计"),
        "可发放量": measure.get("可发放量"),
        "计入可发放": measure.get("计入可发放"),
        "待核说明": measure.get("待核说明"),
        "迁移记录": _migration_record(station_id),
        "备案记录": _filing_records(station_id),
        "历史审批用量": _approval_usage(station_id),
        "历史签收": signed,
        "正在签收": signing,
        "调配记录": allocations,
        "核对联": [
            slip for slip in _slips()
            if station.get("站点名称") in (slip.get("站点") or [])
        ],
    }


def allocation_detail(alloc_id: int) -> dict[str, Any] | None:
    alloc = store.find("material_alloc", alloc_id)
    if alloc is None:
        return None
    station = _station(_int(alloc.get("supply_station_id", 0)))
    station_name = station.get("站点名称") if station else alloc.get("来源站点")

    usage_rows: list[dict[str, Any]] = []
    usage_total = 0
    if station is not None:
        usage = _approval_usage(_int(station.get("id")))
        usage_rows = usage["明细"]
        usage_total = usage["合计瓶数"]
    else:
        for other in store.rows("material_alloc"):
            if other.get("物资名称") != alloc.get("物资名称"):
                continue
            if other.get("status") not in ("运输中", SIGNED):
                continue
            bottles = _allocation_bottles(other, _station(_int(other.get("supply_station_id", 0))))
            usage_rows.append({
                "id": other.get("id"),
                "调配数量": other.get("调配数量"),
                "计量单位": other.get("计量单位"),
                "换算瓶数": bottles,
                "调配状态": other.get("status"),
                "签收状态": other.get("签收状态"),
            })
            usage_total += _int(bottles)

    return {
        **alloc,
        "调配单ID": alloc_id,
        "来源站点名称": station_name,
        # 回查只读历史：原箱数、开单/签收当时规格、实际确认经办人。
        "原箱数": alloc.get("原箱数"),
        "当时包装规格": alloc.get("包装规格快照") or alloc.get("确认时规格"),
        "包装规格快照": alloc.get("包装规格快照"),
        "确认时规格": alloc.get("确认时规格"),
        "实际确认经办人": alloc.get("确认经办人"),
        "签收状态": alloc.get("签收状态") or alloc.get("status"),
        "确认瓶数": alloc.get("确认瓶数"),
        "审批记录": alloc.get("审批记录") or [],
        "历史审批用量": {"合计瓶数": usage_total, "明细": usage_rows},
        "核对联": [
            slip for slip in _slips()
            if alloc_id in (_int(slip.get("旧箱单", 0)), _int(slip.get("新瓶单", 0)))
        ],
        "是否按新规格改写": False,
        "回查说明": "历史调配按当时规格快照和实际确认经办人回查，不受后续新包装规格改写",
    }
