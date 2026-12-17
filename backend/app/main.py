from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse

from . import alerts, auth
from .api import data, simulation, workspace
from .config import settings
from .db import create_schema
from .limits import RateLimit
from .situations import overview
from .store import NoData, Store, get_store

logging.basicConfig(level=logging.INFO)


def prepare(store: Store) -> None:
    store.warm()
    overview(store, store.years[-1], None)  # la tabla de situaciones de la portada


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(create_schema)
    task = None
    try:
        store = await asyncio.to_thread(get_store)
        # El historial de todo el departamento tarda unos segundos: se prepara antes de la primera visita.
        warm = asyncio.create_task(asyncio.to_thread(prepare, store))  # noqa: F841
        task = asyncio.create_task(alerts.watch())
    except NoData as e:
        logging.warning("%s", e)  # la API arranca igual y responde 503 con instrucciones
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="Observatorio geoespacial", version="0.1.0", lifespan=lifespan)
app.add_middleware(RateLimit)
app.add_middleware(GZipMiddleware, minimum_size=2000, compresslevel=4)
app.add_middleware(CORSMiddleware, allow_origins=[settings.web_origin], allow_credentials=True,
                   allow_methods=["*"], allow_headers=["*"])
for module in (auth, data, simulation, workspace):
    app.include_router(module.router)


@app.exception_handler(NoData)
def no_data(_: Request, e: NoData) -> JSONResponse:
    return JSONResponse({"detail": str(e)}, status_code=503)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True}
