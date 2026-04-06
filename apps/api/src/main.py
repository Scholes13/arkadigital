import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from apps.api.src.routers import accounts, analytics, content_runs, dashboard_router, jobs, niches, settings_router, videogen
from apps.api.src.websocket.manager import ConnectionManager
from apps.api.src.websocket.redis_bridge import run_job_event_bridge
from core.agent.bootstrap import bootstrap_agent_system
from shared.logging_setup import configure_logging

configure_logging()
logger = logging.getLogger(__name__)

ws_manager = ConnectionManager()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await bootstrap_agent_system()
    app.state.job_event_stop = asyncio.Event()
    app.state.job_event_bridge_task = asyncio.create_task(
        run_job_event_bridge(
            ws_manager,
            stop_event=app.state.job_event_stop,
        )
    )
    try:
        yield
    finally:
        stop_event = getattr(app.state, "job_event_stop", None)
        bridge_task = getattr(app.state, "job_event_bridge_task", None)
        if stop_event is not None:
            stop_event.set()
        if bridge_task is not None:
            bridge_task.cancel()
            try:
                await bridge_task
            except asyncio.CancelledError:
                pass


app = FastAPI(title="Arka API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(accounts.router, prefix="/api/v1/accounts", tags=["accounts"])
app.include_router(niches.router, prefix="/api/v1/niches", tags=["niches"])
app.include_router(jobs.router, prefix="/api/v1/jobs", tags=["jobs"])
app.include_router(content_runs.router, prefix="/api/v1/content-runs", tags=["content-runs"])
app.include_router(videogen.router, prefix="/api/v1/videogen", tags=["videogen"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["analytics"])
app.include_router(settings_router.router, prefix="/api/v1/settings", tags=["settings"])
app.include_router(dashboard_router.router, prefix="/api/v1/dashboard", tags=["dashboard"])


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    conn_id = await ws_manager.connect(websocket)
    try:
        while True:
            message = await websocket.receive_json()
            response = await ws_manager.handle_message(conn_id, message)
            await websocket.send_json(response)
    except WebSocketDisconnect:
        pass
    except Exception as exc:
        logger.error("WebSocket error for %s: %s", conn_id, exc)
    finally:
        ws_manager.disconnect(conn_id)


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}


@app.get("/health/circuits")
async def circuit_health():
    """Circuit breaker status for all Playwright-backed operations."""
    from core.resilience.circuit_breaker import registry as cb_registry

    breakers = cb_registry.all_snapshots()
    any_open = cb_registry.any_open()
    return {
        "healthy": not any_open,
        "circuits": breakers,
    }
