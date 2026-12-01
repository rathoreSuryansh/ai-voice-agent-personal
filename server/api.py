"""Local API for the operations dashboard."""

from contextlib import asynccontextmanager
from datetime import timedelta
import os
import secrets
from uuid import uuid4

from dotenv import dotenv_values
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from livekit import api as livekit_api
from pydantic import BaseModel, Field

from . import store


@asynccontextmanager
async def lifespan(_: FastAPI):
    if os.getenv("VERCEL") and not os.getenv("DATABASE_URL"):
        raise RuntimeError("A hosted DATABASE_URL is required on Vercel.")
    store.init_db()
    yield


app = FastAPI(title="Harbor Voice API", version="1.0.0", lifespan=lifespan)


@app.middleware("http")
async def protect_demo_api(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.url.path != "/api/health":
        access_code = os.getenv("DEMO_ACCESS_CODE", "")
        if os.getenv("DATABASE_URL") and not access_code:
            return JSONResponse({"detail": "Set DEMO_ACCESS_CODE for the hosted dashboard."}, status_code=503)
        if access_code and not secrets.compare_digest(request.headers.get("X-Demo-Access", ""), access_code):
            return JSONResponse({"detail": "Enter the demo access code."}, status_code=401)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class BookingRequest(BaseModel):
    property_id: int = Field(gt=0)
    slot_id: int = Field(gt=0)
    customer_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(min_length=7, max_length=25)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.post("/api/voice/session")
def voice_session(response: Response):
    """Issue one short-lived browser token; the LiveKit secret stays on the server."""
    config = dotenv_values(store.ROOT / ".env.local")
    def setting(name: str) -> str:
        return (os.getenv(name) or config.get(name) or "").strip()

    url = setting("LIVEKIT_URL")
    key = setting("LIVEKIT_API_KEY")
    secret = setting("LIVEKIT_API_SECRET")
    if not (url.startswith("wss://") and key and secret):
        raise HTTPException(status_code=503, detail="Add your LiveKit project credentials to .env.local first.")

    room_name = f"harbor-web-{uuid4().hex}"
    token = (
        livekit_api.AccessToken(key, secret)
        .with_identity(f"visitor-{uuid4().hex}")
        .with_name("Dashboard visitor")
        .with_ttl(timedelta(minutes=10))
        .with_grants(livekit_api.VideoGrants(
            room_join=True,
            room=room_name,
            can_publish=True,
            can_subscribe=True,
            can_publish_data=False,
            can_publish_sources=["microphone"],
        ))
        .with_room_config(livekit_api.RoomConfiguration(
            agents=[livekit_api.RoomAgentDispatch(agent_name="harbor-property-agent")]
        ))
        .to_jwt()
    )
    response.headers["Cache-Control"] = "no-store"
    return {"url": url, "token": token, "room_name": room_name}


@app.get("/api/overview")
def overview():
    return store.dashboard_stats()


@app.get("/api/properties")
def properties(
    area: str | None = None,
    max_price_inr: int | None = Query(default=None, ge=0),
    bedrooms: int | None = Query(default=None, ge=1),
    property_type: str | None = None,
):
    return store.search_properties(area, max_price_inr, bedrooms, property_type)


@app.get("/api/properties/{property_id}")
def property_detail(property_id: int):
    item = store.get_property(property_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Property not found")
    return item


@app.get("/api/properties/{property_id}/slots")
def slots(property_id: int):
    if store.get_property(property_id) is None:
        raise HTTPException(status_code=404, detail="Property not found")
    return store.available_slots(property_id)


@app.post("/api/bookings", status_code=201)
def book(request: BookingRequest):
    try:
        return store.create_booking(**request.model_dump())
    except store.BookingError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.get("/api/bookings")
def bookings():
    return store.list_bookings()


@app.get("/api/calls")
def calls():
    return store.list_calls()


# The packaged build serves the dashboard from the same local origin as the API.
dashboard_dist = store.ROOT / "frontend" / "dist"
if dashboard_dist.is_dir():
    app.mount("/", StaticFiles(directory=dashboard_dist, html=True), name="dashboard")
