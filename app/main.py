"""FastAPI application factory, lifespan management, middleware stack, and router wiring."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.infrastructure.config.container import AppContainer, build_container
from app.infrastructure.config.logging import configure_logging, get_logger
from app.infrastructure.config.settings import Settings, get_settings
from app.infrastructure.exception.handlers import register_exception_handlers
from app.infrastructure.input.adapter.rest.middlewares.correlation import CorrelationMiddleware
from app.infrastructure.input.adapter.rest.middlewares.rate_limit import RateLimitMiddleware
from app.infrastructure.input.adapter.rest.middlewares.security_headers import (
    SecurityHeadersMiddleware,
)
from app.infrastructure.input.adapter.rest.routers.branches import router as branches_router
from app.infrastructure.input.adapter.rest.routers.health import router as health_router

_EXPOSED_DIAGNOSTIC_HEADERS: list[str] = [
    "X-Correlation-ID",
    "X-Cache",
    "X-Cache-TTL",
    "X-Cache-Backend",
    "X-Response-Time-Ms",
    "Retry-After",
]


def _bind_container_to_state(fastapi_app: FastAPI, container: AppContainer) -> None:
    fastapi_app.state.settings = container.settings
    fastapi_app.state.container = container
    fastapi_app.state.availability_use_case = container.availability_service
    fastapi_app.state.list_branches_use_case = container.branch_directory_service
    fastapi_app.state.get_branch_use_case = container.branch_directory_service
    fastapi_app.state.health_check_use_case = container.observability_service
    fastapi_app.state.cache_stats_use_case = container.observability_service
    fastapi_app.state.cache_backend = container.cache.backend


def create_app(
    settings: Settings | None = None,
    *,
    container: AppContainer | None = None,
) -> FastAPI:
    """Create and configure the Branch Availability Service FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging(
        log_level=resolved_settings.log_level,
        secrets_to_scrub=resolved_settings.api_key_list,
    )
    logger = get_logger("app.lifecycle")

    active_container = container or build_container(resolved_settings)
    owns_container = container is None

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI) -> AsyncIterator[None]:
        current_container: AppContainer = fastapi_app.state.container
        if owns_container and current_container.http_client.is_closed:
            current_container = build_container(resolved_settings)
            _bind_container_to_state(fastapi_app, current_container)
        logger.info(
            "service_started",
            app_name=resolved_settings.app_name,
            app_version=resolved_settings.app_version,
            app_env=resolved_settings.app_env,
        )
        try:
            yield
        finally:
            if owns_container:
                await current_container.aclose()
            logger.info("service_stopped", app_name=resolved_settings.app_name)

    fastapi_app = FastAPI(
        title="Banco Pichincha Branch Availability Service",
        version=resolved_settings.app_version,
        description=(
            "BIAN-aligned microservice for Banco Pichincha commercial branch discovery "
            "(Branch Location Management) and multi-provider servicing availability "
            "(Branch Location Operations)."
        ),
        lifespan=lifespan,
    )

    _bind_container_to_state(fastapi_app, active_container)
    register_exception_handlers(fastapi_app)

    # Middleware order: last added is outermost (runs first on request, last on response).
    fastapi_app.add_middleware(
        RateLimitMiddleware,
        max_requests=resolved_settings.rate_limit_requests_per_minute,
        window_seconds=resolved_settings.rate_limit_window_seconds,
    )
    fastapi_app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins_list,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["X-API-Key", "X-Correlation-ID", "Accept", "Content-Type"],
        expose_headers=_EXPOSED_DIAGNOSTIC_HEADERS,
    )
    fastapi_app.add_middleware(SecurityHeadersMiddleware)
    fastapi_app.add_middleware(CorrelationMiddleware)

    fastapi_app.include_router(branches_router)
    fastapi_app.include_router(health_router)

    return fastapi_app


app = create_app()
