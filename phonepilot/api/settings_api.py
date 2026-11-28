"""设置 / 提示词 / 应用卡片 API。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from phonepilot.api.deps import get_current_user, get_db, get_state
from phonepilot.core import AppError, audit_log
from phonepilot.models import AppCard, Prompt, User
from phonepilot.schemas import AppCardIn, PromptIn, SettingsUpdate
from phonepilot.settings_service import get_llm_config, load_settings, save_settings

router = APIRouter(prefix="/api/v1", tags=["settings"])


@router.get("/settings")
async def get_settings_values(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    state = get_state(request)
    eff = load_settings(db, state.env_settings)
    out = eff.to_dict(mask_secrets=True)
    return out


@router.put("/settings")
async def update_settings(
    body: SettingsUpdate, request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)
):
    if user.role != "admin":
        raise AppError("FORBIDDEN", "仅管理员可修改设置", 403)
    state = get_state(request)
    rejected = save_settings(db, body.values or {}, state.env_settings)
    audit_log(db, user.id, user.username, "settings.update", "settings", None,
              {"keys": list((body.values or {}).keys()), "rejected": rejected})
    eff = load_settings(db, state.env_settings)
    return {"ok": True, "rejected": rejected, "values": eff.to_dict()}


@router.post("/settings/llm/test")
async def test_llm(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """用当前 LLM 配置发送一次最小请求。"""
    state = get_state(request)
    eff = load_settings(db, state.env_settings)
    cfg = get_llm_config(eff, state.env_settings)
    if cfg["provider"] == "mock":
        return {"ok": True, "message": "mock provider 无需测试", "model": cfg["model"]}
    from phonepilot.llm.gateway import BaseGateway, LLMMessage, build_gateway

    gw: BaseGateway = build_gateway(cfg)
    try:
        result = await gw.complete([LLMMessage(role="user", content="回复：OK")])
        return {"ok": True, "message": f"模型 {result.model} 响应: {result.text[:80]}", "model": result.model}
    except AppError as e:
        return {"ok": False, "message": e.message}


# ---------------- 应用卡片 ----------------
cards = APIRouter(prefix="/api/v1/app-cards", tags=["app-cards"])


@cards.get("")
async def list_cards(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = db.query(AppCard).order_by(AppCard.id.desc()).all()
    return {"items": [
        {"id": c.id, "package_name": c.package_name, "app_name": c.app_name,
         "notes": c.notes, "tips": c.tips, "selectors": c.selectors or {}}
        for c in items
    ]}


@cards.post("", status_code=201)
async def upsert_card(body: AppCardIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    card = db.query(AppCard).filter(AppCard.package_name == body.package_name).first()
    if card is None:
        card = AppCard(package_name=body.package_name)
        db.add(card)
    card.app_name = body.app_name
    card.notes = body.notes
    card.tips = body.tips
    card.selectors = body.selectors
    db.commit()
    return {"id": card.id, "package_name": card.package_name}


@cards.delete("/{card_id}")
async def delete_card(card_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    card = db.query(AppCard).filter(AppCard.id == card_id).first()
    if card is None:
        raise AppError("NOT_FOUND", "卡片不存在", 404)
    db.delete(card)
    db.commit()
    return {"ok": True}


# ---------------- 提示词 ----------------
prompts = APIRouter(prefix="/api/v1/prompts", tags=["prompts"])


@prompts.get("")
async def list_prompts(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    items = db.query(Prompt).order_by(Prompt.name, Prompt.version.desc()).all()
    return {"items": [
        {"id": p.id, "name": p.name, "version": p.version, "template": p.template, "model_hint": p.model_hint}
        for p in items
    ]}


@prompts.post("", status_code=201)
async def create_prompt(body: PromptIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    if user.role != "admin":
        raise AppError("FORBIDDEN", "仅管理员可修改提示词", 403)
    last = (
        db.query(Prompt).filter(Prompt.name == body.name)
        .order_by(Prompt.version.desc()).first()
    )
    p = Prompt(
        name=body.name, version=(last.version + 1) if last else 1,
        template=body.template, model_hint=body.model_hint,
    )
    db.add(p)
    db.commit()
    audit_log(db, user.id, user.username, "prompt.create", "prompt", p.id, {"name": body.name, "version": p.version})
    return {"id": p.id, "name": p.name, "version": p.version}
