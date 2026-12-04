"""FastAPI REST routers for BIAN branch management, availability, and observability."""

from app.infrastructure.input.adapter.rest.routers.branches import router as branches_router
from app.infrastructure.input.adapter.rest.routers.health import router as health_router

__all__ = ["branches_router", "health_router"]
