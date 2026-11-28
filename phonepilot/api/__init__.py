"""API 路由聚合。"""

from fastapi import APIRouter

from phonepilot.api import admin, approvals, auth, clients, devices, runs, schedules, settings_api, tasks

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(devices.router)
api_router.include_router(devices.groups)
api_router.include_router(clients.router)
api_router.include_router(clients.ws_router)
api_router.include_router(tasks.router)
api_router.include_router(runs.router)
api_router.include_router(runs.artifacts)
api_router.include_router(schedules.router)
api_router.include_router(approvals.router)
api_router.include_router(admin.router)
api_router.include_router(settings_api.router)
api_router.include_router(settings_api.cards)
api_router.include_router(settings_api.prompts)
