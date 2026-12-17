import asyncio
import logging
from pathlib import Path
import threading
from typing import Any, Optional
from fastapi import FastAPI, File, Form, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
import uvicorn
from app.dashboard.dashboard_command import DashboardCommand
from app.dashboard.dashboard_transform import DashboardTransform

logger = logging.getLogger(__name__)


class FanControlRequest(BaseModel):
    node_id: str
    enabled: bool
    duration_s: int = 120


class FanAutoRequest(BaseModel):
    node_id: str


class SimulationRequest(BaseModel):
    node_id: str
    enabled: bool
    overrides: Optional[dict[str, Any]] = None


class RegisterNodeRequest(BaseModel):
    node_id: str


class NodeVisibilityRequest(BaseModel):
    node_id: str
    visible: bool


class DashboardServer:
    """Web Server cục bộ (FastAPI + WebSocket) chạy nền cùng tiến trình PC Gateway."""

    def __init__(
        self,
        transformer: DashboardTransform,
        command_handler: DashboardCommand,
        dataflow_traffic: Any = None,
        ota_manager: Any = None,
        serial_client: Any = None,
        cloud_cuc: Any = None,
        host: str = "127.0.0.1",
        port: int = 8000,
    ) -> None:
        self.host = host
        self.port = port
        self._transformer = transformer
        self._command = command_handler
        self._traffic = dataflow_traffic
        self._ota_manager = ota_manager
        self._serial_client = serial_client
        self._cloud_cuc = cloud_cuc

        self._clients: set[WebSocket] = set()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._server: Optional[uvicorn.Server] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        self._static_dir = Path(__file__).resolve().parent / "static"
        self.app = self._create_app()

    def _create_app(self) -> FastAPI:
        app = FastAPI(title="Smart Granary Local Dashboard", docs_url=None, redoc_url=None)
        app.mount("/static", StaticFiles(directory=str(self._static_dir)), name="static")

        @app.on_event("startup")
        async def _on_startup() -> None:
            self._loop = asyncio.get_running_loop()
            asyncio.create_task(self._background_ticker())

        @app.get("/")
        async def index() -> FileResponse:
            return FileResponse(self._static_dir / "index.html")

        @app.get("/api/state")
        async def get_state() -> dict[str, Any]:
            return self._transformer.build_full_snapshot(
                ota_manager=self._ota_manager,
                serial_client=self._serial_client,
                cloud_cuc=self._cloud_cuc,
            )

        @app.get("/api/history/{node_id}")
        async def get_history(node_id: str) -> dict[str, Any]:
            return {"node_id": node_id, "points": self._transformer.get_history(node_id)}

        @app.post("/api/fan")
        async def post_fan(req: FanControlRequest) -> JSONResponse:
            res = self._command.control_fan(req.node_id, req.enabled, req.duration_s)
            if res.get("log"):
                await self._broadcast_async({"event": "command_log", "data": res["log"]})
            modes = self._transformer.sync_control_modes(self._traffic)
            if modes:
                await self._broadcast_async({"event": "modes_updated", "data": modes})
            return JSONResponse(status_code=200 if res["ok"] else 400, content=res)

        @app.post("/api/fan/auto")
        async def post_fan_auto(req: FanAutoRequest) -> JSONResponse:
            res = self._command.release_manual_override(req.node_id)
            if res.get("log"):
                await self._broadcast_async({"event": "command_log", "data": res["log"]})
            modes = self._transformer.sync_control_modes(self._traffic)
            if modes:
                await self._broadcast_async({"event": "modes_updated", "data": modes})
            return JSONResponse(status_code=200, content=res)

        @app.post("/api/simulation")
        async def post_simulation(req: SimulationRequest) -> JSONResponse:
            res = self._command.set_simulation(req.node_id, req.enabled, req.overrides)
            if res.get("log"):
                await self._broadcast_async({"event": "command_log", "data": res["log"]})
            return JSONResponse(status_code=200 if res["ok"] else 400, content=res)

        @app.post("/api/nodes/register")
        async def post_register_node(req: RegisterNodeRequest) -> JSONResponse:
            res = self._command.register_node(req.node_id)
            if res.get("zone"):
                await self._broadcast_async(
                    {
                        "event": "node_status_updated",
                        "data": {"type": "zone", "zone": res["zone"]},
                    }
                )
            if res.get("log"):
                await self._broadcast_async({"event": "command_log", "data": res["log"]})
            return JSONResponse(status_code=200 if res["ok"] else 400, content=res)

        @app.post("/api/nodes/remove")
        async def post_remove_node(req: RegisterNodeRequest) -> JSONResponse:
            res = self._command.remove_node(req.node_id)
            if res.get("ok"):
                await self._broadcast_async(
                    {
                        "event": "zone_removed",
                        "data": {"node_id": res["node_id"]},
                    }
                )
            if res.get("log"):
                await self._broadcast_async({"event": "command_log", "data": res["log"]})
            return JSONResponse(status_code=200 if res["ok"] else 400, content=res)

        @app.post("/api/nodes/visibility")
        async def post_node_visibility(req: NodeVisibilityRequest) -> JSONResponse:
            res = self._command.set_node_visibility(req.node_id, req.visible)
            if res.get("zone"):
                await self._broadcast_async(
                    {
                        "event": "node_status_updated",
                        "data": {"type": "zone", "zone": res["zone"]},
                    }
                )
            if res.get("log"):
                await self._broadcast_async({"event": "command_log", "data": res["log"]})
            return JSONResponse(status_code=200 if res["ok"] else 400, content=res)

        @app.post("/api/ota/upload")
        async def post_ota_upload(
            target_node_id: str = Form(...),
            firmware_file: UploadFile = File(...),
        ) -> JSONResponse:
            raw = await firmware_file.read()
            res = self._command.start_ota_upload(
                target_node_id=target_node_id,
                filename=firmware_file.filename or "firmware.bin",
                file_bytes=raw,
            )
            if res.get("log"):
                await self._broadcast_async({"event": "command_log", "data": res["log"]})
            await self._broadcast_async(
                {
                    "event": "ota_progress",
                    "data": self._transformer.format_ota_status(self._ota_manager),
                }
            )
            return JSONResponse(status_code=200 if res["ok"] else 400, content=res)

        @app.websocket("/ws")
        async def websocket_endpoint(ws: WebSocket) -> None:
            await ws.accept()
            self._clients.add(ws)
            try:
                snapshot = self._transformer.build_full_snapshot(
                    ota_manager=self._ota_manager,
                    serial_client=self._serial_client,
                    cloud_cuc=self._cloud_cuc,
                )
                await ws.send_json({"event": "snapshot", "data": snapshot})
                while True:
                    await ws.receive_text()
            except WebSocketDisconnect:
                pass
            finally:
                self._clients.discard(ws)

        return app

    async def _background_ticker(self) -> None:
        """Cập nhật định kỳ đếm ngược quyền thủ công, tiến độ OTA và trạng thái kết nối."""
        last_ota_busy = False
        while not self._stop_event.is_set():
            await asyncio.sleep(0.5)
            if not self._clients:
                continue

            modes = self._transformer.sync_control_modes(self._traffic)
            if modes:
                await self._broadcast_async({"event": "modes_updated", "data": modes})

            ota_status = self._transformer.format_ota_status(self._ota_manager)
            if ota_status["is_busy"] or last_ota_busy:
                await self._broadcast_async({"event": "ota_progress", "data": ota_status})
            if last_ota_busy and not ota_status["is_busy"] and ota_status.get("last_result"):
                res_ok = ota_status["last_result"] == "completed"
                target = ota_status.get("last_target_node_id") or "unknown"
                msg = ota_status.get("last_message") or ("Hoàn tất" if res_ok else "Thất bại")
                log_entry = self._transformer.append_command_log(
                    node_id=target,
                    action="ota.done",
                    detail=f"Nạp OTA {'thành công' if res_ok else 'thất bại'}: {msg}",
                    source="OTAManager",
                    status="COMPLETED" if res_ok else "FAILED",
                )
                await self._broadcast_async({"event": "command_log", "data": log_entry})
            last_ota_busy = ota_status["is_busy"]

            serial_ok = bool(self._serial_client.is_connected()) if self._serial_client else False
            cloud_ok = (
                bool(self._cloud_cuc.cloud.is_connected())
                if (self._cloud_cuc and hasattr(self._cloud_cuc, "cloud"))
                else False
            )
            await self._broadcast_async(
                {
                    "event": "gateway_status",
                    "data": {"serial_connected": serial_ok, "cloud_connected": cloud_ok},
                }
            )

    async def _broadcast_async(self, message: dict[str, Any]) -> None:
        if not self._clients:
            return
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    def broadcast_threadsafe(self, message: dict[str, Any]) -> None:
        """Cho phép các luồng đồng bộ (Dispatcher / Serial) đẩy dữ liệu ra WebSocket."""
        if self._loop is None or not self._clients:
            return
        asyncio.run_coroutine_threadsafe(self._broadcast_async(message), self._loop)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        config = uvicorn.Config(
            self.app,
            host=self.host,
            port=self.port,
            log_level="warning",
            access_log=False,
        )
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(
            target=self._server.run, name="local-dashboard-server", daemon=True
        )
        self._thread.start()
        logger.info("[Dashboard] Local Web Dashboard khởi chạy tại http://%s:%d", self.host, self.port)

    def stop(self) -> None:
        self._stop_event.set()
        if self._server is not None:
            self._server.should_exit = True