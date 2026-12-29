from typing import Annotated

from app.approvals import ApprovalError, ApprovalStore, get_approval_store
from app.auth import bearer_scheme, require_api_key
from app.rate_limit import enforce_rate_limit
from fastapi import APIRouter, Depends, HTTPException, Request

router = APIRouter(
    prefix="/approvals",
    tags=["approvals"],
    dependencies=[
        Depends(require_api_key),
        Depends(bearer_scheme),
        Depends(enforce_rate_limit),
    ],
)


def _response(request: Request, approval) -> dict:
    return {
        "approval_id": approval.approval_id,
        "status": approval.status.value,
        "created_at": approval.created_at.isoformat(),
        "expires_at": approval.expires_at.isoformat(),
        "resolved_at": approval.resolved_at.isoformat() if approval.resolved_at else None,
        "resolved_by": approval.resolved_by,
    }


@router.post("/{approval_id}/approve")
async def approve(
    approval_id: str,
    request: Request,
    store: Annotated[ApprovalStore, Depends(get_approval_store)],
) -> dict:
    try:
        approval = await store.approve(approval_id, resolved_by="api")
    except ApprovalError as exc:
        status_code = {
            "not_found": 404,
            "expired": 410,
            "already_terminal": 409,
        }.get(exc.code, 409)
        raise HTTPException(status_code=status_code, detail=exc.code) from exc
    return _response(request, approval)


@router.post("/{approval_id}/deny")
async def deny(
    approval_id: str,
    request: Request,
    store: Annotated[ApprovalStore, Depends(get_approval_store)],
) -> dict:
    try:
        approval = await store.deny(approval_id, resolved_by="api")
    except ApprovalError as exc:
        status_code = {
            "not_found": 404,
            "expired": 410,
            "already_terminal": 409,
        }.get(exc.code, 409)
        raise HTTPException(status_code=status_code, detail=exc.code) from exc
    return _response(request, approval)
