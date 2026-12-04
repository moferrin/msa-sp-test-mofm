"""Single-process launcher running Provider A (8001), B (8002), and C (8003) simulators."""

import asyncio
import os
import signal
from contextlib import suppress

import uvicorn

from providers_sim.provider_a import app as provider_a_app
from providers_sim.provider_b import app as provider_b_app
from providers_sim.provider_c import app as provider_c_app


def _build_servers() -> list[uvicorn.Server]:
    host = os.getenv("PROVIDERS_HOST", "127.0.0.1")
    log_level = os.getenv("PROVIDERS_LOG_LEVEL", "info").lower()
    configs = [
        (provider_a_app, int(os.getenv("PROVIDER_A_PORT", "8001"))),
        (provider_b_app, int(os.getenv("PROVIDER_B_PORT", "8002"))),
        (provider_c_app, int(os.getenv("PROVIDER_C_PORT", "8003"))),
    ]
    servers: list[uvicorn.Server] = []
    for sim_app, port in configs:
        config = uvicorn.Config(
            app=sim_app,
            host=host,
            port=port,
            log_level=log_level,
            access_log=False,
        )
        server = uvicorn.Server(config=config)
        # Signal handling is coordinated centrally by the launcher.
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        servers.append(server)
    return servers


async def serve_all() -> None:
    """Start all three provider simulators concurrently with clean shutdown."""
    servers = _build_servers()
    loop = asyncio.get_running_loop()

    def _request_shutdown() -> None:
        for server in servers:
            server.should_exit = True

    for sig in (signal.SIGINT, signal.SIGTERM):
        with suppress(NotImplementedError):
            loop.add_signal_handler(sig, _request_shutdown)

    print(
        "Starting external provider simulators: "
        "Provider A (8001), Provider B (8002), Provider C (8003). Press Ctrl+C to stop."
    )
    tasks = [asyncio.create_task(server.serve()) for server in servers]
    try:
        await asyncio.gather(*tasks)
    finally:
        for server in servers:
            server.should_exit = True
        for task in tasks:
            if not task.done():
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task


def main() -> None:
    """Entry point for running all local provider simulators."""
    with suppress(KeyboardInterrupt):
        asyncio.run(serve_all())


if __name__ == "__main__":
    main()
