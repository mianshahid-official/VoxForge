"""
VoxForge Studio — Modal Cloud Deployment
- CPU workers: FastAPI server + parallel Playwright map/motion/Stickadox renderers
- T4 GPU worker: Final video compilation (FFmpeg)
"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import modal

APP_NAME = "voxforge-studio"
REMOTE_ROOT = "/root/voxforge"
VOLUME_PATH = "/data/projects"

IGNORE_PATTERNS = [
    ".git",
    ".git/**",
    ".venv",
    ".venv/**",
    "venv",
    "venv/**",
    "projects",
    "projects/**",
    "**/node_modules",
    "**/node_modules/**",
    "**/__pycache__",
    "**/__pycache__/**",
    "**/*.mp4",
    "**/*.webm",
    "**/*.zip",
    ".env",
    "share_for_review",
    "share_for_review/**",
]

voxforge_image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install(
        "ffmpeg",
        "curl",
        "ca-certificates",
        "gnupg",
        "libnss3",
        "libnspr4",
        "libatk1.0-0",
        "libatk-bridge2.0-0",
        "libcups2",
        "libdrm2",
        "libxkbcommon0",
        "libxcomposite1",
        "libxdamage1",
        "libxfixes3",
        "libxrandr2",
        "libgbm1",
        "libasound2",
        "libpango-1.0-0",
        "libcairo2",
    )
    .run_commands(
        "curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && apt-get install -y nodejs"
    )
    .pip_install(
        "fastapi>=0.110.0",
        "uvicorn[standard]>=0.27.0",
        "pydantic>=2.6.0",
        "groq>=0.11.0",
        "google-genai>=1.0.0",
        "Pillow>=10.0.0",
        "httpx>=0.27.0",
        "requests>=2.31.0",
        "numpy>=1.26.0",
        "python-multipart>=0.0.9",
    )
    .env({"PYTHONPATH": REMOTE_ROOT, "PYTHONUNBUFFERED": "1"})
    .add_local_dir("app", remote_path=f"{REMOTE_ROOT}/app", copy=True, ignore=IGNORE_PATTERNS)
    .add_local_dir("backend", remote_path=f"{REMOTE_ROOT}/backend", copy=True, ignore=IGNORE_PATTERNS)
    .add_local_dir("config", remote_path=f"{REMOTE_ROOT}/config", copy=True, ignore=IGNORE_PATTERNS)
    .run_commands(
        f"cd {REMOTE_ROOT}/app/engines/mapcast && npm install --omit=dev && npx playwright install chromium && (npx playwright install-deps chromium || true)",
        f"cd {REMOTE_ROOT}/app/engines/stickadox && npm install && npm run build",
    )
)

projects_volume = modal.Volume.from_name("voxforge-projects", create_if_missing=True)
voxforge_secret = modal.Secret.from_name("voxforge-env")

app = modal.App(
    name=APP_NAME,
    image=voxforge_image,
    secrets=[voxforge_secret],
)


@app.function(
    cpu=2.0,
    memory=2048,
    timeout=600,
    volumes={VOLUME_PATH: projects_volume},
)
@modal.asgi_app()
def fastapi_app():
    """FastAPI backend endpoint running on a CPU container."""
    sys.path.insert(0, REMOTE_ROOT)
    os.chdir(REMOTE_ROOT)
    from backend.server import app as web_app

    return web_app


@app.function(
    cpu=4.0,
    memory=4096,
    timeout=900,
    max_containers=20,
    volumes={VOLUME_PATH: projects_volume},
)
def render_scene_worker(job: Dict[str, Any]) -> Dict[str, Any]:
    """
    CPU worker for rendering a single map, custom HTML/SVG, or motion scene.
    Intended to be fanned out in parallel via `render_scene_worker.map(jobs)`.
    """
    sys.path.insert(0, REMOTE_ROOT)
    os.chdir(REMOTE_ROOT)
    from app.core.map_engine import MapEngine
    from app.core.motion_engine import MotionGraphicsEngine
    from app.models.scene import VisualScene

    kind = job.get("kind", "motion")
    out_dir = Path(job["output_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    sc = VisualScene.model_validate(job["scene"])
    w = int(job.get("width", 1280))
    h = int(job.get("height", 720))
    fps = int(job.get("fps", 24))

    if kind == "map":
        MapEngine.render_all_map_scenes([sc], out_dir, width=w, height=h, fps=fps, force=True)
        out_path = sc.map_video_path
    else:
        MotionGraphicsEngine.render_all_motion_scenes([sc], out_dir, width=w, height=h, fps=fps, force=True)
        out_path = sc.motion_video_path

    projects_volume.commit()
    return {"scene_id": sc.scene_id, "kind": kind, "output": out_path}


@app.function(
    gpu="T4",
    cpu=4.0,
    memory=8192,
    timeout=1800,
    volumes={VOLUME_PATH: projects_volume},
)
def render_final_video_gpu(
    project_name: str,
    scenes_data: List[Dict[str, Any]],
    audio_path: str,
    output_video_path: str,
    narration_data: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """
    T4 GPU container for final FFmpeg video compilation.
    """
    import subprocess

    sys.path.insert(0, REMOTE_ROOT)
    os.chdir(REMOTE_ROOT)
    from app.core.video_renderer import VideoRenderer
    from app.models.scene import VisualScene
    from app.models.timeline import NarrationData
    from app.models.video_config import (
        AspectRatio,
        MotionPreset,
        TransitionStyle,
        VideoOverlay,
        VideoRenderSettings,
    )

    projects_volume.reload()
    nvenc_check = subprocess.run(
        ["ffmpeg", "-hide_banner", "-encoders"],
        capture_output=True,
        text=True,
        check=False,
    )
    has_nvenc = "h264_nvenc" in (nvenc_check.stdout or "")

    scenes = [VisualScene.model_validate(s) for s in scenes_data]
    narration = NarrationData.model_validate(narration_data) if narration_data else None
    cfg = VideoRenderSettings(
        aspect_ratio=AspectRatio.LANDSCAPE_16_9,
        fps=30,
        motion_preset=MotionPreset.SUBTLE_ALTERNATING,
        video_overlay=VideoOverlay.SUBTLE_VIGNETTE,
        transition_style=TransitionStyle.RANDOM,
    )
    out = VideoRenderer.render_video_sync(
        scenes=scenes,
        audio_path=audio_path,
        output_video_path=output_video_path,
        settings=cfg,
        narration=narration,
    )
    projects_volume.commit()
    return {
        "project": project_name,
        "output": out,
        "gpu": "T4",
        "has_nvenc": has_nvenc,
    }


@app.function(
    gpu="T4",
    cpu=2.0,
    memory=4096,
    timeout=120,
)
def smoke_test_gpu() -> Dict[str, Any]:
    """Quick smoke check on the T4 GPU container."""
    import subprocess

    smi = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True, check=False)
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, check=False)
    return {
        "gpu": (smi.stdout or smi.stderr or "").strip(),
        "has_nvenc": "h264_nvenc" in (enc.stdout or ""),
        "ffmpeg_ok": enc.returncode == 0,
    }
