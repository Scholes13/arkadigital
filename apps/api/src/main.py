import logging

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from apps.api.src.routers import accounts, analytics, jobs, niches, settings_router, videogen
from apps.api.src.websocket.manager import ConnectionManager

logger = logging.getLogger(__name__)

app = FastAPI(title="Arka API", version="0.1.0")

ws_manager = ConnectionManager()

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
app.include_router(videogen.router, prefix="/api/v1/videogen", tags=["videogen"])
app.include_router(analytics.router, prefix="/api/v1/analytics", tags=["analytics"])
app.include_router(settings_router.router, prefix="/api/v1/settings", tags=["settings"])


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
