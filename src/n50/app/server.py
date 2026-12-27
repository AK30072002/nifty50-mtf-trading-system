"""The dashboard. Listens on this computer only."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from ..market.model import TF
from .engine import Engine

STATIC = Path(__file__).parent / "static"


def make_app(engine: Engine, port: int) -> FastAPI:
    app = FastAPI(title="n50", docs_url=None, redoc_url=None, openapi_url=None)
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        # Stops other websites open in the same browser from reading prices or pressing buttons here.
        if request.headers.get("host") not in hosts:
            return JSONResponse({"detail": "wrong host"}, 403)
        if request.method == "POST" and request.headers.get("x-n50") != "1":
            return JSONResponse({"detail": "blocked"}, 403)
        r = await call_next(request)
        r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
        r.headers["Cache-Control"] = "no-store"
        return r

    def known(symbol: str) -> str:
        if symbol not in engine.runners:
            raise HTTPException(404, "unknown symbol")
        return symbol

    @app.get("/")
    def page():
        return FileResponse(STATIC / "index.html")

    @app.get("/app.js")
    def js():
        return FileResponse(STATIC / "app.js", media_type="text/javascript")

    @app.get("/app.css")
    def css():
        return FileResponse(STATIC / "app.css", media_type="text/css")

    @app.get("/api/state")
    def state():
        return {**engine.view, "approval": engine.approval}

    @app.get("/api/symbol/{symbol}")
    def symbol(symbol: str, tf: str = "5m"):
        known(symbol)
        if tf not in TF:
            raise HTTPException(404, "unknown timeframe")
        try:
            return engine.ask(lambda: dict(chart=engine.candles(symbol, tf), timeframes=engine.timeframes(symbol)), 3)
        except TimeoutError:
            raise HTTPException(503, "busy") from None

    @app.post("/api/stop")
    def stop_trading():
        engine.tell(lambda: setattr(engine, "manual_halt", True))
        return {"ok": True}

    @app.post("/api/resume")
    def resume():
        def go():
            engine.manual_halt = False
            engine.desk.halted = None
        engine.tell(go)
        return {"ok": True}

    @app.post("/api/close-all")
    def close_all():
        engine.tell(lambda: engine.desk.close_all(dict(engine.desk.last), engine.now(), "closed by you"))
        return {"ok": True}

    @app.post("/api/approve/{position_id}")
    def approve(position_id: int, yes: bool):
        return {"ok": engine.answer(position_id, yes)}

    @app.post("/api/hold/{position_id}")
    def hold(position_id: int, yes: bool):
        return {"ok": engine.ask(lambda: engine.answer_hold(position_id, yes))}

    return app
