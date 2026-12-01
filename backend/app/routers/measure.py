"""计量核对路由：旧箱单签收、新瓶单审批、交接确认和回查详情。

所有业务判断都在 app/services/measure.py，这里只做参数校验和分派。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from app.services import measure

router = APIRouter(prefix="/api/measure", tags=["计量核对"])


class MigrationPayload(BaseModel):
    operator: str = "物资中心值班员"


class FilingPayload(BaseModel):
    spec: str
    per_box: int
    batch: str | None = None
    operator: str = "物资中心值班员"


class SignoffPayload(BaseModel):
    operator: str = "调配班值班员"
    remark: str | None = None


class ApprovalPayload(BaseModel):
    operator: str = "调配班值班员"
    remark: str | None = None


class HandoverPayload(BaseModel):
    operator: str = "调配班值班员"
    remark: str | None = None


class RequestPayload(BaseModel):
    operator: str = "调配班值班员"
    remark: str | None = None


def _not_found(message: str) -> HTTPException:
    return HTTPException(status_code=404, detail=message)


@router.get("/stations")
def list_station_measures(
    material_name: str = Query(default="饮用水", description="物资名称"),
) -> dict:
    """汇总新计量的可发放量；待核站点保留原数量但不计入。"""
    return measure.available_quantity(material_name)


@router.get("/stations/{station_id}")
def read_station_detail(station_id: int) -> dict:
    """物资储备列表页的站点核对详情：当时箱数、已确认规格、审批用量、签收状态。"""
    detail = measure.station_detail(station_id)
    if detail is None:
        raise _not_found(f"储备站 {station_id} 不存在或已归档")
    return detail


@router.post("/stations/{station_id}/migrate")
def migrate_station(station_id: int, payload: MigrationPayload | None = None) -> dict:
    """迁移站点旧数量到新计量；同一站点重复迁移只记一次。"""
    body = payload or MigrationPayload()
    return measure.migrate_station(station_id, operator=body.operator)


@router.post("/stations/{station_id}/file-spec")
def file_station_spec(station_id: int, payload: FilingPayload) -> dict:
    """补备案包装规格（如乙站迟到的12瓶/箱）；备案不额外增加瓶数。"""
    return measure.file_spec(
        station_id,
        spec=payload.spec,
        per_box=payload.per_box,
        batch=payload.batch,
        operator=payload.operator,
    )


@router.get("/allocations/{alloc_id}")
def read_allocation_detail(alloc_id: int) -> dict:
    """调配单回查：原箱数、当时规格、实际确认经办人、审批用量与签收状态。"""
    detail = measure.allocation_detail(alloc_id)
    if detail is None:
        raise _not_found(f"调配单 {alloc_id} 不存在或已归档")
    return detail


@router.get("/allocations/{alloc_id}/execution")
def read_alloc_execution(alloc_id: int) -> dict:
    """核对新瓶单何时可执行，以及两站的换算与建议来源。"""
    result = measure.request_execution(alloc_id)
    if not result.get("ok"):
        raise _not_found(str(result.get("message")))
    return result


@router.post("/allocations/{alloc_id}/signoff")
def confirm_allocation_signoff(
    alloc_id: int, payload: SignoffPayload | None = None
) -> dict:
    """确认旧箱单签收：按当时规格记账，保留原箱数和实际经办人。"""
    body = payload or SignoffPayload()
    return measure.confirm_signoff(alloc_id, operator=body.operator, remark=body.remark)


@router.post("/allocations/{alloc_id}/approve")
def approve_allocation(alloc_id: int, payload: ApprovalPayload | None = None) -> dict:
    """审批新瓶单：先核对可发放量，审批通过后登记为有效承诺。"""
    body = payload or ApprovalPayload()
    return measure.approve_allocation(alloc_id, operator=body.operator, remark=body.remark)


@router.get("/reconcile-slips")
def list_reconcile_slips() -> dict:
    """计量核对联列表：旧箱单与新瓶单并行办理的联单。"""
    slips = measure.listing_slips()
    return {"items": slips, "total": len(slips)}


@router.get("/reconcile-slips/{slip_id}")
def read_reconcile_slip(slip_id: int) -> dict:
    detail = measure.reconcile_slip_detail(slip_id)
    if detail is None:
        raise _not_found(f"计量核对联 {slip_id} 不存在")
    return detail


@router.post("/reconcile-slips/{slip_id}/signoff")
def signoff_on_slip(slip_id: int, payload: SignoffPayload | None = None) -> dict:
    """在计量核对联上办理旧箱单签收。"""
    body = payload or SignoffPayload()
    return measure.confirm_slip_signoff(slip_id, operator=body.operator, remark=body.remark)


@router.post("/reconcile-slips/{slip_id}/approve")
def approve_on_slip(slip_id: int, payload: ApprovalPayload | None = None) -> dict:
    """在计量核对联上办理新瓶单审批。"""
    body = payload or ApprovalPayload()
    return measure.approve_slip_request(slip_id, operator=body.operator, remark=body.remark)


@router.post("/reconcile-slips/{slip_id}/handover")
def handover_on_slip(slip_id: int, payload: HandoverPayload | None = None) -> dict:
    """交接确认：继续确认有效承诺，存量不重复计入。"""
    body = payload or HandoverPayload()
    return measure.confirm_handover(slip_id, operator=body.operator, remark=body.remark)
