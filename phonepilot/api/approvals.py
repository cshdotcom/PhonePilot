"""审批 API。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from phonepilot.api.deps import get_current_user, get_db, get_state
from phonepilot.core import AppError, audit_log, utcnow
from phonepilot.models import Approval, User
from phonepilot.schemas import ApprovalDecision

router = APIRouter(prefix="/api/v1/approvals", tags=["approvals"])


def _dict(a: Approval) -> dict:
    return {
        "id": a.id, "run_id": a.run_id, "step_id": a.step_id, "risk_type": a.risk_type,
        "payload": a.payload, "status": a.status,
        "decided_by": a.decided_by,
        "decided_at": a.decided_at.isoformat() + "Z" if a.decided_at else None,
        "decided_reason": a.decided_reason,
        "created_at": a.created_at.isoformat() + "Z" if a.created_at else None,
    }


@router.get("")
async def list_approvals(
    status: str = "pending", limit: int = 50, db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    q = db.query(Approval)
    if status and status != "all":
        q = q.filter(Approval.status == status)
    items = q.order_by(Approval.id.desc()).limit(max(1, min(limit, 200))).all()
    return {"items": [_dict(a) for a in items]}


@router.get("/{approval_id}")
async def get_approval(approval_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    a = db.query(Approval).filter(Approval.id == approval_id).first()
    if a is None:
        raise AppError("NOT_FOUND", f"审批 {approval_id} 不存在", 404)
    return _dict(a)


async def _decide(
    approval_id: int, body: ApprovalDecision, approve: bool, request: Request,
    db: Session, user: User,
):
    state = get_state(request)
    if user.role == "viewer":
        raise AppError("FORBIDDEN", "viewer 角色不能审批", 403)
    a = db.query(Approval).filter(Approval.id == approval_id).first()
    if a is None:
        raise AppError("NOT_FOUND", f"审批 {approval_id} 不存在", 404)
    if a.status != "pending":
        raise AppError("BAD_STATE", f"审批已处理（{a.status}）", 409)
    a.status = "approved" if approve else "rejected"
    a.decided_by = user.id
    a.decided_at = utcnow()
    a.decided_reason = (body.reason or "")[:500]
    db.add(a)
    db.commit()
    state.hub.publish(a.run_id, {"type": "approval.decided", "approval_id": a.id, "approved": approve})
    audit_log(
        db, user.id, user.username, "approval.approve" if approve else "approval.reject",
        "approval", a.id, {"run_id": a.run_id, "reason": a.decided_reason},
    )
    return _dict(a)


@router.post("/{approval_id}/approve")
async def approve(
    approval_id: int, body: ApprovalDecision, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    return await _decide(approval_id, body, True, request, db, user)


@router.post("/{approval_id}/reject")
async def reject(
    approval_id: int, body: ApprovalDecision, request: Request,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    return await _decide(approval_id, body, False, request, db, user)
