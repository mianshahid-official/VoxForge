"""
FastAPI application entry point for PromptBeast backend.
"""
import os
from pathlib import Path
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from backend.api.router import api_router

from backend.config import backend_config

app = FastAPI(
    title="PromptBeast Cloud AI API",
    description="Cloud AI inference backend for narration-to-storyboard generation targeting Qwen 30B models.",
    version="1.0.0"
)

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def root():
    return {
        "status": "online",
        "service": "PromptBeast Cloud AI Backend",
        "model": backend_config.model_name,
        "gpu": backend_config.gpu_type,
        "version": "1.0.0",
        "endpoints": {
            "health": "/api/v1/health",
            "test_connection": "/api/v1/test_connection",
            "jobs": "/api/v1/jobs",
            "docs": "/docs"
        }
    }


@app.get("/health")
def root_health():
    return {
        "status": "healthy",
        "service": "PromptBeast Cloud AI Backend",
        "model": backend_config.model_name,
        "gpu": backend_config.gpu_type,
        "version": "1.0.0"
    }


@app.get("/api/v1/cloud-files/{project_id}/{filename}")
def download_cloud_file(project_id: str, filename: str):
    """Download generated prompt txt or rendered MP4 from Modal volume."""
    safe_proj = Path(project_id).name
    safe_file = Path(filename).name
    vol_root = Path(os.environ.get("VOXFORGE_PROJECTS_DIR", "/data/projects"))
    target = vol_root / safe_proj / safe_file
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"File not found: {safe_proj}/{safe_file}")
    return FileResponse(path=str(target), filename=safe_file)


app.include_router(api_router)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
