"""社区共管执行交接 API：现场回执、缺岗续办联、续办与办结核验。

前缀：/api/handover
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.services import handover
from app.services import service_for

router = APIRouter(prefix="/api/handover", tags=["执行交接"])

MODULE = "community"


def _require_module(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


class ReceiptPayload(BaseModel):
    reporter_id: int | None = None
    reporter_name: str = ""
    team: str = ""
    location: str = ""
    materials: list[str] | str = Field(default_factory=list)
    completed_actions: list[str] | str = Field(default_factory=list)
    signed: bool = False
    complete: bool | None = None
    receipt_no: str | None = None
    client_token: str | None = None
    submitted_at: str | None = None


class DeliveryPayload(BaseModel):
    receipt_ids: list[int] | None = None
    role: str | None = "值班负责人"


class AcceptancePayload(BaseModel):
    receipt_ids: list[int] | None = None
    reviewer: str = "保护站值班员"
    role: str | None = "值班负责人"


class ClaimPayload(BaseModel):
    receiver_id: int | None = None
    receiver_name: str
    receiver_team: str = ""
    role: str | None = "值班负责人"


def _result(ok: bool, message: str, **extra: Any) -> dict[str, Any]:
    return {"ok": ok, "message": message, **extra}


@router.post("/{module}/{task_id}/receipts")
def submit_receipt(module: str, task_id: int, payload: ReceiptPayload) -> dict[str, Any]:
    """登记一张现场回执（可在断网时先提交，联网后再送达）。"""
    _require_module(module)
    receipt, message = handover.submit_receipt(
        module, task_id,
        reporter_id=payload.reporter_id,
        reporter_name=payload.reporter_name,
        team=payload.team,
        location=payload.location,
        materials=payload.materials,
        completed_actions=payload.completed_actions,
        signed=payload.signed,
        complete=payload.complete,
        receipt_no=payload.receipt_no,
        client_token=payload.client_token,
        submitted_at=payload.submitted_at,
    )
    if receipt is None:
        return _result(False, message)
    return _result(True, message, receipt=handover._receipt_public(receipt))


@router.post("/{module}/{task_id}/receipts/deliver")
def deliver_receipts(module: str, task_id: int, payload: DeliveryPayload) -> dict[str, Any]:
    """保护站恢复联网后，把同一事项的多张回执一起送达。"""
    _require_module(module)
    receipts, message = handover.deliver_receipts(
        module, task_id, receipt_ids=payload.receipt_ids, role=payload.role
    )
    if receipts is None:
        return _result(False, message)
    return _result(
        True, message,
        receipts=[handover._receipt_public(row) for row in receipts],
    )


@router.post("/{module}/{task_id}/receipts/accept")
def accept_receipts(module: str, task_id: int, payload: AcceptancePayload) -> dict[str, Any]:
    """受理已送达回执：采用一张覆盖未完动作的完整回执，其余留档。"""
    _require_module(module)
    adopted, message = handover.accept_receipts(
        module, task_id,
        reviewer=payload.reviewer,
        role=payload.role,
        receipt_ids=payload.receipt_ids,
    )
    if adopted is None:
        return _result(False, message)
    snapshot, _ = handover.task_snapshot(module, task_id)
    return _result(
        True, message,
        accepted_receipt=handover._receipt_public(adopted),
        task=snapshot,
    )


@router.get("/departures")
def list_departures(
    status: str | None = Query(default=None),
    volunteer_id: int | None = Query(default=None),
) -> dict[str, Any]:
    """缺岗续办联列表（志愿者管理用）。"""
    slips, message = handover.list_departures(status=status, volunteer_id=volunteer_id)
    return _result(True, message, items=slips, total=len(slips))


@router.post("/departures/{slip_id}/claim")
def claim_departure(slip_id: int, payload: ClaimPayload) -> dict[str, Any]:
    """负责人领取缺岗续办联，指定接手人后续办社区任务。"""
    slip, message = handover.claim_departure(
        slip_id,
        receiver_id=payload.receiver_id,
        receiver_name=payload.receiver_name,
        receiver_team=payload.receiver_team,
        role=payload.role,
    )
    if slip is None:
        return _result(False, message)
    return _result(True, message, handover_slip=slip)


@router.get("/volunteers/{volunteer_id}/receipts")
def list_volunteer_receipts(
    volunteer_id: int,
    viewer_id: int | None = Query(default=None),
    viewer_role: str | None = Query(default=None),
) -> dict[str, Any]:
    """队员断线/离岗重试后，按本人编号找回自己留下的回执与原共管事项。"""
    receipts, message = handover.list_my_receipts(
        reporter_id=volunteer_id, viewer_id=viewer_id, viewer_role=viewer_role
    )
    if receipts is None:
        return _result(False, message, receipts=[])
    return _result(True, message, receipts=receipts)


@router.get("/{module}/{task_id}")
def get_task_snapshot(
    module: str,
    task_id: int,
    viewer_id: int | None = Query(default=None),
    viewer_role: str | None = Query(default=None),
) -> dict[str, Any]:
    """核清原共管事项：已收材料、未完动作、回执和交接状态（断线重试同样可用）。"""
    _require_module(module)
    snapshot, message = handover.task_snapshot(
        module, task_id, viewer_id=viewer_id, viewer_role=viewer_role
    )
    if snapshot is None:
        raise HTTPException(status_code=404, detail=message)
    return _result(True, message, **snapshot)


@router.get("/{module}/{task_id}/receipts")
def get_task_receipts(
    module: str,
    task_id: int,
    viewer_id: int | None = Query(default=None),
    viewer_role: str | None = Query(default=None),
) -> dict[str, Any]:
    """查看事项回执；未授权队员只能看到自己留下的实地回执。"""
    _require_module(module)
    receipts, message = handover.task_receipts(
        module, task_id, viewer_id=viewer_id, viewer_role=viewer_role
    )
    if receipts is None:
        raise HTTPException(status_code=404, detail=message)
    return _result(True, message, receipts=receipts)


