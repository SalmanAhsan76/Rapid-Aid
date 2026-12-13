import os
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .accounts import router as accounts_router
from .facilities import router as facilities_router
from .fleet import router as fleet_router
from .road_tiles import router as road_router
from .reports import office_router, public_router

local_frontend_origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3100",
    "http://127.0.0.1:3100",
]
frontend_origin = os.getenv("FRONTEND_ORIGIN")

app = FastAPI(title="Rapid AID API")
app.include_router(accounts_router)
app.include_router(office_router)
app.include_router(public_router)
app.include_router(fleet_router)
app.include_router(facilities_router)
app.include_router(road_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[frontend_origin] if frontend_origin else local_frontend_origins,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Content-Type", "X-Rapid-Portal"],
    allow_credentials=True,
)


@app.exception_handler(RequestValidationError)
async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"loc": error["loc"], "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})


@app.get("/health")
async def health() -> dict[str, Literal["ok"]]:
    return {"status": "ok"}
