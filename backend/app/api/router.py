from fastapi import APIRouter

from app.api.routes import admin, analyses, auth, dashboard, notifications, projects, system, tickets

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(projects.router)
api_router.include_router(analyses.router)
api_router.include_router(tickets.router)
api_router.include_router(notifications.router)
api_router.include_router(dashboard.router)
api_router.include_router(system.router)
api_router.include_router(admin.router)
