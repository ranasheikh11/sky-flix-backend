from fastapi import APIRouter

from app.api.v1 import app_update, browser, extract, health, rules, search, sites

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(extract.router)
api_router.include_router(search.router)
api_router.include_router(sites.router)
api_router.include_router(browser.router)
api_router.include_router(rules.router)
api_router.include_router(app_update.router)
