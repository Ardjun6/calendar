"""
Web UI Module for Calendar Bot Dashboard.
Serves the static frontend and integrates with the existing API.
"""

import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

# Get the directory where this module is located
WEB_DIR = Path(__file__).parent
TEMPLATES_DIR = WEB_DIR / "templates"
STATIC_DIR = WEB_DIR / "static"


def setup_web_ui(app: FastAPI) -> None:
    """
    Set up the web UI routes on the FastAPI application.

    Args:
        app: The FastAPI application instance
    """
    # Mount static files
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # Serve the main page
    @app.get("/", include_in_schema=False)
    @app.get("/dashboard", include_in_schema=False)
    @app.get("/calendar", include_in_schema=False)
    @app.get("/events", include_in_schema=False)
    @app.get("/settings", include_in_schema=False)
    async def serve_ui():
        """Serve the main UI page."""
        index_path = TEMPLATES_DIR / "index.html"
        if index_path.exists():
            return FileResponse(index_path)
        return {"error": "UI not found", "path": str(index_path)}


def get_web_dir() -> Path:
    """Get the web directory path."""
    return WEB_DIR


def get_static_dir() -> Path:
    """Get the static files directory path."""
    return STATIC_DIR


def get_templates_dir() -> Path:
    """Get the templates directory path."""
    return TEMPLATES_DIR
