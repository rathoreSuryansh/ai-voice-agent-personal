"""Vercel's FastAPI entrypoint; local Uvicorn still uses server.api:app."""

from server.api import app
