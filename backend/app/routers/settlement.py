"""验收结算路由：完工验收按批次签发核对清册、办结核销、重新取得并下载凭据包。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.services.settlement import settlement_service

router = APIRouter(prefix="/api/accept/settlement", tags=["验收结算"])


class IssuePayload(BaseModel):
    批次号: str
    结算员: str
    请求号: str | None = None


class SettlePayload(BaseModel):
    凭据编号: str
    结算员: str | None = None


@router.post("/issue")
def issue_voucher(payload: IssuePayload) -> dict[str, Any]:
    """签发核对清册；同一请求重复提交时返回同一份核销凭据。"""
    voucher, message = settlement_service.issue(payload.批次号, payload.结算员, payload.请求号)
    return {"ok": voucher is not None, "message": message, "voucher": voucher}


@router.get("/{batch}")
def list_vouchers(batch: str) -> dict[str, Any]:
    """按原批号重新取得本批已签发的核对清册。"""
    items = settlement_service.list_vouchers(batch)
    return {"ok": True, "items": items, "total": len(items)}


@router.get("/{batch}/export")
def export_vouchers(
    batch: str, 凭据编号: str | None = Query(default=None)
) -> StreamingResponse:
    """下载验收结算凭据包；办结后重新下载仍可取得当次清册与历史核销回执。"""
    text, message = settlement_service.export_csv(batch, 凭据编号)
    if text is None:
        raise HTTPException(status_code=404, detail=message)
    return StreamingResponse(
        iter([text]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="settlement-{batch}.csv"'},
    )


@router.post("/{batch}/settle")
def settle_voucher(batch: str, payload: SettlePayload) -> dict[str, Any]:
    """办结核对清册：确认同步台账单并出具核销回执，同一费用只受理一次。"""
    voucher, message = settlement_service.settle(batch, payload.凭据编号, payload.结算员)
    return {"ok": voucher is not None, "message": message, "voucher": voucher}
