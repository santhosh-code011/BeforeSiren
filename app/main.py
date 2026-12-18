"""
BeforeSiren FastAPI Application — REST API, WebSocket Telemetry Stream, and Static UI.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Set

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from config import SIM_TICK_HZ
from app.simulator import BeforeSirenSimulator


ROOT_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT_DIR / "static"

sim = BeforeSirenSimulator()
ws_clients: Set[WebSocket] = set()
_sim_task: asyncio.Task | None = None


class SpeedPayload(BaseModel):
    speed: float


class SfPayload(BaseModel):
    sf: int


class HospitalDecisionPayload(BaseModel):
    decision: str
    reason: str = ""


async def _simulation_loop() -> None:
    interval = 1.0 / SIM_TICK_HZ
    while True:
        try:
            state = sim.step(interval)
            if ws_clients:
                dead: list[WebSocket] = []
                for ws in list(ws_clients):
                    try:
                        await ws.send_json(state)
                    except Exception:
                        dead.append(ws)
                for ws in dead:
                    ws_clients.discard(ws)
        except asyncio.CancelledError:
            break
        except Exception:
            pass
        await asyncio.sleep(interval)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _sim_task
    sim.detector.load_model()
    _sim_task = asyncio.create_task(_simulation_loop())
    try:
        yield
    finally:
        if _sim_task is not None:
            _sim_task.cancel()
            try:
                await _sim_task
            except asyncio.CancelledError:
                pass


app = FastAPI(
    title="BeforeSiren — Road Safety Hackathon 2027 Simulation PoC",
    version="1.0.0",
    lifespan=lifespan,
)

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
async def index() -> FileResponse:
    index_file = ROOT_DIR / "index.html"
    if not index_file.exists():
        index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        raise HTTPException(status_code=404, detail="Frontend index.html not found")
    return FileResponse(str(index_file))


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {
        "status": "ok",
        "simulation": True,
        "model_active": sim.detector.ml_model is not None,
        "ml_model_name": sim.detector.ml_model_name,
        "state": sim.state_machine.state,
    }


@app.get("/api/state")
async def get_state() -> Dict[str, Any]:
    return sim.get_state()


@app.post("/api/scenario/{name}")
async def run_scenario(name: str) -> Dict[str, Any]:
    res = sim.trigger_scenario(name)
    if not res.get("ok") and "error" in res:
        raise HTTPException(status_code=400, detail=res["error"])
    return {"result": res, "state": sim.get_state()}


@app.post("/api/speed")
async def set_speed(payload: SpeedPayload) -> Dict[str, Any]:
    sim.sim_speed = max(0.25, min(10.0, float(payload.speed)))
    return {"sim_speed": sim.sim_speed}


@app.post("/api/sf")
async def set_sf(payload: SfPayload) -> Dict[str, Any]:
    sf = max(7, min(12, int(payload.sf)))
    sim.network.spreading_factor = sf
    return {"spreading_factor": sim.network.spreading_factor}


@app.post("/api/pause")
async def toggle_pause() -> Dict[str, Any]:
    sim.paused = not sim.paused
    return {"paused": sim.paused}


@app.post("/api/hospital/{hospital_id}/decide")
async def hospital_decide(hospital_id: str, payload: HospitalDecisionPayload) -> Dict[str, Any]:
    ev = sim.dispatch.force_hospital_decision(hospital_id, payload.decision, payload.reason)
    if ev is None:
        raise HTTPException(status_code=400, detail="Hospital is not currently awaiting decision")
    if ev["type"] == "hospital_accepted":
        sim.state_machine.mark_accepted(sim.sim_t, ev["hospital_name"])
        sim.state_machine.mark_ambulance_dispatched(sim.sim_t, ev["hospital_name"])
        sim._log(
            "DISPATCH",
            "success",
            f"Accepted by {ev['hospital_name']}",
            f"Manual 112 confirmation — Ambulance dispatched ({ev['distance_km']} km, ETA {ev['eta_min']} min)",
        )
    else:
        sim._log(
            "DISPATCH",
            "warning",
            f"{ev['rejected_name']} {ev['status']}",
            f"{ev['reason']}. Escalating to {ev['next_name'] or 'backup queue'}...",
        )
    return {"event": ev, "state": sim.get_state()}


@app.post("/api/replay/start")
async def replay_start() -> Dict[str, Any]:
    return sim.start_replay()


@app.post("/api/replay/stop")
async def replay_stop() -> Dict[str, Any]:
    sim.stop_replay()
    return {"ok": True}


@app.get("/api/export")
async def export_json() -> JSONResponse:
    data = sim.export_json()
    return JSONResponse(
        content=data,
        headers={"Content-Disposition": 'attachment; filename="beforesiren_incident_export.json"'},
    )


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    ws_clients.add(websocket)
    try:
        await websocket.send_json(sim.get_state())
        while True:
            # Keep connection alive; accept optional ping/commands from client
            msg = await websocket.receive_text()
            if msg == "ping":
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        ws_clients.discard(websocket)
    except Exception:
        ws_clients.discard(websocket)
