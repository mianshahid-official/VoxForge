"""
VoxForge Studio — Modal Cloud Deployment
- 30 parallel CPU workers: FastAPI server, Stage 1-3 orchestration, Playwright map/motion/Stickadox renderers
- 4 parallel L4 GPU workers: Chunked Stage 4 FFmpeg compilation (h264_nvenc) + fast concat
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List

import modal

APP_NAME = "voxforge-studio"
REMOTE_ROOT = "/root/voxforge"
VOLUME_PATH = "/data/projects"
PUBLIC_BASE_URL = "https://joybenny444--voxforge-studio-fastapi-app.us-east.modal.run"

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
    .env(
        {
            "PYTHONPATH": REMOTE_ROOT,
            "PYTHONUNBUFFERED": "1",
            "VOXFORGE_PROJECTS_DIR": VOLUME_PATH,
        }
    )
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
status_dict = modal.Dict.from_name("voxforge-status", create_if_missing=True)


def _set_status(project_id: str, phase: str, message: str, done: int = 0, total: int = 0) -> None:
    try:
        import time as _t
        status_dict[project_id] = {
            "phase": phase,
            "message": message,
            "done": done,
            "total": total,
            "ts": round(_t.time(), 2),
        }
    except Exception:
        pass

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
    """FastAPI backend + cloud file download server (CPU container)."""
    sys.path.insert(0, REMOTE_ROOT)
    os.chdir(REMOTE_ROOT)
    from backend.server import app as web_app

    return web_app


@app.function(
    cpu=4.0,
    memory=4096,
    timeout=900,
    max_containers=30,
    volumes={VOLUME_PATH: projects_volume},
)
def render_scene_worker(job: Dict[str, Any]) -> Dict[str, Any]:
    """
    CPU worker (up to 30 parallel containers) for rendering maps & custom HTML/SVG/motion clips.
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
    cpu=4.0,
    memory=8192,
    timeout=3600,
    volumes={VOLUME_PATH: projects_volume},
)
def prepare_project_cloud(
    project_id: str,
    script_text: str,
    speech_json_text: str,
    audio_filename: str,
    style_id: str = "century_old_photograph",
    subject_id: str = "history",
    animation_ratio: Optional[float] = None,
    language: str = "en",
    narrator_preset: str = "none",
    map_style: str = "imperial_atlas",
) -> Dict[str, Any]:
    """
    CPU orchestrator on Modal:
    1. Runs Stage 1 (Story Intelligence) & Stage 2 (Storyboard with animation_ratio)
    2. Runs Stage 3 image-prompt expansion + map/HTML spec generation
    3. Fans out map & custom HTML/SVG rendering across up to 30 Modal CPU workers
    4. Saves timeline.json + image_prompts_only.txt to Volume and returns download URL
    """
    from concurrent.futures import ThreadPoolExecutor

    sys.path.insert(0, REMOTE_ROOT)
    os.chdir(REMOTE_ROOT)

    from app.ai.gemini_engine import GeminiEngine
    from app.ai.groq_engine import GroqEngine
    from app.core.map_engine import MapEngine
    from app.core.motion_engine import MotionGraphicsEngine
    from app.models.project import ProjectConfig
    from app.models.timeline import NarrationData
    from app.presets.loader import PresetManager
    from backend.pipeline.stage1_story_intelligence import Stage1StoryIntelligence
    from backend.pipeline.stage2_visual_storyboard import Stage2VisualStoryboard
    from backend.pipeline.stage3_prompt_generation import Stage3PromptGeneration

    projects_volume.reload()
    proj_dir = Path(VOLUME_PATH) / Path(project_id).name
    proj_dir.mkdir(parents=True, exist_ok=True)
    maps_dir = proj_dir / "maps"
    motion_dir = proj_dir / "motion"
    stick_dir = proj_dir / "stickadox"
    for d in (maps_dir, motion_dir, stick_dir):
        d.mkdir(parents=True, exist_ok=True)

    (proj_dir / "script.txt").write_text(script_text, encoding="utf-8")
    (proj_dir / "speech.json").write_text(speech_json_text, encoding="utf-8")

    sp = json.loads(speech_json_text)
    if "duration_seconds" not in sp:
        words = sp.get("words") or []
        sp["duration_seconds"] = float(words[-1].get("end", 0.0)) if words else 0.0
    narration = NarrationData.model_validate(sp)

    gem = GeminiEngine()
    groq = GroqEngine()
    llm_engine = gem if gem.has_keys() else groq

    style_preset = PresetManager.get_style_by_id(style_id)
    subject_preset = PresetManager.get_subject_by_id(subject_id)
    cfg = ProjectConfig(
        subject_id=subject_id,
        visual_style_id=style_id,
        animation_ratio=(None if animation_ratio is None else float(animation_ratio)),
        language=language,
        narrator_preset=narrator_preset,
        map_style=map_style,
    )

    print(f"[STAGE 1] Running Story Intelligence ({len(script_text)} chars)...", flush=True)
    _set_status(project_id, "stage1", f"Running Story Intelligence ({len(script_text)} chars)...")
    story_intel = Stage1StoryIntelligence.execute(
        story_text=script_text,
        subject_preset=subject_preset,
        style_preset=style_preset,
        engine=llm_engine,
    )

    print(f"[STAGE 2] Running Visual Storyboard (animation_ratio={animation_ratio})...", flush=True)
    _set_status(project_id, "stage2", f"Running Visual Storyboard (ratio={animation_ratio})...")
    scenes = Stage2VisualStoryboard.execute(
        story_intelligence=story_intel,
        narration=narration,
        story_text=script_text,
        style_preset=style_preset,
        config=cfg,
        engine=llm_engine,
        animation_ratio=(None if animation_ratio is None else float(animation_ratio)),
        language=language,
        project_dir=proj_dir,
    )

    map_scenes = [s for s in scenes if s.is_map_scene]
    stick_scenes = [s for s in scenes if not s.is_map_scene and s.is_stickadox_scene]
    motion_scenes = [s for s in scenes if not s.is_map_scene and not s.is_stickadox_scene and s.is_motion_scene]
    print(
        f"[STAGE 3] Total={len(scenes)} | Maps={len(map_scenes)} | Stickadox={len(stick_scenes)} | Motion={len(motion_scenes)}",
        flush=True,
    )
    _set_status(
        project_id,
        "stage3_llm",
        f"Generating image prompts & designing {len(map_scenes)} maps + {len(stick_scenes)+len(motion_scenes)} animations...",
    )

    story_ctx = str(getattr(story_intel, "story_bible", {}).get("logline", "") or "")
    style_label = getattr(style_preset, "name", None) or style_id

    def _design_maps():
        if not map_scenes:
            return
        with ThreadPoolExecutor(max_workers=6) as pool:
            def _dm(sc):
                sc.map_spec = MapEngine.direct_map_spec_with_llm(
                    sc, story_context=story_ctx, style_name=style_label, engine=llm_engine,
                    language=language, map_style=map_style,
                )
            list(pool.map(_dm, map_scenes))

    def _design_html(target_list):
        if not target_list:
            return
        with ThreadPoolExecutor(max_workers=6) as pool:
            def _dh(sc):
                sc.motion_spec = MotionGraphicsEngine.direct_custom_html_with_llm(
                    sc, story_context=story_ctx, style_id=style_id, engine=llm_engine,
                    width=1280, height=720, fps=24, language=language,
                )
            list(pool.map(_dh, target_list))

    non_img_set = {s.scene_id for s in (map_scenes + stick_scenes + motion_scenes)}
    for s in scenes:
        if s.scene_id in non_img_set:
            s.is_approved = True
            if not (s.prompt and s.prompt.strip()):
                s.prompt = f"[ANIMATION] {s.visual_subject or s.scene_id}"

    with ThreadPoolExecutor(max_workers=4) as top_pool:
        f_prompts = top_pool.submit(
            Stage3PromptGeneration.execute,
            storyboard=scenes,
            story_intelligence=story_intel,
            style_preset=style_preset,
            engine=llm_engine,
            batch_size=15 if gem.has_keys() else 8,
            config=cfg,
            force_regenerate=False,
        )
        f_maps = top_pool.submit(_design_maps)
        f_stick = top_pool.submit(_design_html, stick_scenes)
        f_mot = top_pool.submit(_design_html, motion_scenes)
        f_prompts.result()
        f_maps.result()
        f_stick.result()
        f_mot.result()

    for s in scenes:
        if s.scene_id in non_img_set:
            s.is_approved = False

    jobs = []
    for sc in map_scenes:
        jobs.append({"kind": "map", "scene": sc.model_dump(), "output_dir": str(maps_dir), "width": 1280, "height": 720, "fps": 24})
    for sc in stick_scenes:
        jobs.append({"kind": "stick", "scene": sc.model_dump(), "output_dir": str(stick_dir), "width": 1280, "height": 720, "fps": 24})
    for sc in motion_scenes:
        jobs.append({"kind": "motion", "scene": sc.model_dump(), "output_dir": str(motion_dir), "width": 1280, "height": 720, "fps": 24})

    print(f"[MODAL FAN-OUT] Rendering {len(jobs)} animated clips across up to 30 CPU workers...", flush=True)
    _set_status(project_id, "animations", f"Rendering {len(jobs)} animations across up to 30 CPU workers...", 0, len(jobs))
    rendered_map: Dict[str, str] = {}
    if jobs:
        done_anim = 0
        for res in render_scene_worker.map(jobs):
            done_anim += 1
            if res.get("output"):
                rendered_map[f"{res['kind']}:{res['scene_id']}"] = res["output"]
            if done_anim % 5 == 0 or done_anim == len(jobs):
                _set_status(project_id, "animations", f"Rendered {done_anim}/{len(jobs)} animations", done_anim, len(jobs))

    for sc in map_scenes:
        sc.map_video_path = rendered_map.get(f"map:{sc.scene_id}") or str(maps_dir / f"scene_{sc.scene_id}.mp4")
    for sc in stick_scenes:
        p = rendered_map.get(f"stick:{sc.scene_id}")
        sc.stickadox_video_path = p
        sc.motion_video_path = p
        sc.prompt = f"[CUSTOM ANIMATION] {sc.visual_subject}"
    for sc in motion_scenes:
        sc.motion_video_path = rendered_map.get(f"motion:{sc.scene_id}")

    prompt_lines = []
    still_count = 0
    for sc in scenes:
        if sc.needs_still_image_export:
            still_count += 1
            prompt_lines.append((sc.prompt or sc.visual_description or sc.visual_subject).strip())

    prompts_txt = "\n\n".join(prompt_lines) + "\n"
    (proj_dir / "image_prompts_only.txt").write_text(prompts_txt, encoding="utf-8")

    timeline_payload = {
        "project_id": project_id,
        "audio_filename": audio_filename,
        "duration_seconds": narration.duration_seconds,
        "total_scenes": len(scenes),
        "still_image_scenes": still_count,
        "style_id": style_id,
        "language": language,
        "narrator_preset": narrator_preset,
        "map_style": map_style,
        "scenes": [sc.model_dump() for sc in scenes],
    }
    (proj_dir / "timeline.json").write_text(json.dumps(timeline_payload, indent=2), encoding="utf-8")
    projects_volume.commit()

    _set_status(project_id, "prompts_ready", f"Prompts ready ({still_count} still prompts, {len(jobs)} animations)", len(jobs), len(jobs))
    prompts_url = f"{PUBLIC_BASE_URL}/api/v1/cloud-files/{project_id}/image_prompts_only.txt"
    return {
        "project_id": project_id,
        "total_scenes": len(scenes),
        "still_image_scenes": still_count,
        "map_videos": len(map_scenes),
        "stickadox_videos": len(stick_scenes),
        "motion_videos": len(motion_scenes),
        "prompts_url": prompts_url,
        "prompts_text": prompts_txt,
    }


@app.function(
    gpu="L4",
    cpu=8.0,
    memory=12288,
    timeout=1800,
    max_containers=4,
    volumes={VOLUME_PATH: projects_volume},
)
def render_chunk_l4(chunk_job: Dict[str, Any]) -> Dict[str, Any]:
    """
    One of up to 4 parallel L4 GPU workers rendering a timeline chunk with h264_nvenc.
    """
    sys.path.insert(0, REMOTE_ROOT)
    os.chdir(REMOTE_ROOT)
    os.environ["VOXFORGE_USE_NVENC"] = "1"

    # Debian 12 FFmpeg 5.1.9 h264_nvenc can mismatch Modal host driver flags; libx264 ultrafast
    # across 4 parallel Modal containers renders reliably and fast with zero NVENC errors.
    os.environ["VOXFORGE_USE_NVENC"] = "0"
    from app.core.video_renderer import VideoRenderer
    from app.models.scene import VisualScene
    from app.models.timeline import NarrationData
    from app.models.video_config import (
        AspectRatio,
        MotionPreset,
        SubtitleConfig,
        SubtitlePreset,
        TransitionStyle,
        VideoOverlay,
        VideoRenderSettings,
    )

    projects_volume.reload()
    chunk_idx = int(chunk_job["chunk_idx"])
    proj_dir = Path(chunk_job["proj_dir"])
    chunks_dir = proj_dir / "chunks"
    chunks_dir.mkdir(parents=True, exist_ok=True)

    audio_full = proj_dir / chunk_job["audio_filename"]
    t0 = float(chunk_job["t0"])
    t1 = float(chunk_job["t1"])
    chunk_dur = max(0.5, t1 - t0)

    chunk_audio = chunks_dir / f"chunk_{chunk_idx:02d}.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-ss", f"{t0:.3f}", "-t", f"{chunk_dur:.3f}",
            "-i", str(audio_full),
            "-ar", "44100", "-ac", "2",
            str(chunk_audio),
        ],
        check=True,
    )

    scenes = [VisualScene.model_validate(s) for s in chunk_job["scenes"]]
    narration = NarrationData.model_validate(chunk_job["narration"]) if chunk_job.get("narration") else None
    chunk_mp4 = chunks_dir / f"chunk_{chunk_idx:02d}.mp4"

    narrator_ovl_path = None
    if chunk_job.get("narrator_preset") == "scholar_historian":
        from app.core.historian_overlay import HistorianOverlayEngine
        if HistorianOverlayEngine.is_available():
            narrator_ovl_path = HistorianOverlayEngine.render_narrator_overlay(
                output_webm=chunks_dir / f"host_{chunk_idx:02d}.webm",
                duration_sec=chunk_dur,
                narration=narration,
                fps=24,
            )

    chunk_style_id = str(chunk_job.get("style_id") or "")
    is_archival_static = "century_old" in chunk_style_id.lower()
    cfg = VideoRenderSettings(
        aspect_ratio=AspectRatio.LANDSCAPE_16_9,
        fps=30,
        motion_preset=MotionPreset.STATIC if is_archival_static else MotionPreset.STATIC,
        video_overlay=VideoOverlay.SUBTLE_VIGNETTE,
        transition_style=TransitionStyle.CUT,
        narrator_overlay_path=narrator_ovl_path,
        language=str(chunk_job.get("language", "en") or "en"),
        style_id=chunk_style_id,
        subtitles=SubtitleConfig(
            enabled=True,
            preset=SubtitlePreset.HORMOZI_KARAOKE,
            is_karaoke=True,
            font_name="Impact",
            font_size=56,
            primary_color_hex="#FFFFFF",
            highlight_color_hex="#FFD700",
            outline_color_hex="#000000",
            outline_width=3,
        ),
    )

    def _on_prog(pct, msg):
        if int(pct) % 20 == 0 or pct >= 99:
            print(f"[L4 CHUNK {chunk_idx} {pct:5.1f}%] {msg}", flush=True)
            _set_status(Path(chunk_job["proj_dir"]).name, "l4_render", f"L4 Chunk {chunk_idx + 1}: {pct:.0f}% - {msg}", int(pct), 100)

    VideoRenderer.render_video_sync(
        scenes=scenes,
        audio_path=str(chunk_audio),
        output_video_path=str(chunk_mp4),
        settings=cfg,
        narration=narration,
        progress_callback=_on_prog,
    )
    projects_volume.commit()
    return {"chunk_idx": chunk_idx, "path": str(chunk_mp4)}


@app.function(
    gpu="L4",
    cpu=8.0,
    memory=12288,
    timeout=1800,
    volumes={VOLUME_PATH: projects_volume},
)
def render_final_video_gpu(project_id: str, images_zip_name: str = "images.zip") -> Dict[str, Any]:
    """
    Splits the timeline across 4 parallel L4 GPU workers (h264_nvenc), then fast-concats final_video.mp4.
    """
    sys.path.insert(0, REMOTE_ROOT)
    os.chdir(REMOTE_ROOT)

    from app.models.scene import VisualScene

    projects_volume.reload()
    proj_dir = Path(VOLUME_PATH) / Path(project_id).name
    tl = json.loads((proj_dir / "timeline.json").read_text(encoding="utf-8"))
    sp = json.loads((proj_dir / "speech.json").read_text(encoding="utf-8"))
    if "duration_seconds" not in sp:
        sp["duration_seconds"] = float(tl.get("duration_seconds", 0.0))

    images_dir = proj_dir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    zip_path = proj_dir / Path(images_zip_name).name
    if zip_path.is_file():
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(images_dir)
        projects_volume.commit()

    img_files = sorted(
        [p for p in images_dir.rglob("*") if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")],
        key=lambda p: p.name,
    )
    img_cursor = 0
    scenes: List[VisualScene] = []
    for item in tl["scenes"]:
        sc = VisualScene.model_validate(item)
        if sc.needs_image_prompt and not sc.rendered_video_path:
            if img_cursor < len(img_files):
                sc.image_path = str(img_files[img_cursor])
                img_cursor += 1
        scenes.append(sc)

    num_chunks = min(4, max(1, len(scenes) // 10 or 1))
    chunk_size = (len(scenes) + num_chunks - 1) // num_chunks
    raw_words = sp.get("words") or []

    chunk_jobs = []
    for k in range(num_chunks):
        sub = scenes[k * chunk_size : (k + 1) * chunk_size]
        if not sub:
            continue
        t0 = float(sub[0].start)
        t1 = float(sub[-1].end)
        min_wi = min(s.start_word_index for s in sub)
        max_wi = max(s.end_word_index for s in sub)

        shifted_scenes = []
        for s in sub:
            d = s.model_dump()
            d["start"] = round(float(s.start) - t0, 3)
            d["end"] = round(float(s.end) - t0, 3)
            d["start_word_index"] = max(0, int(s.start_word_index) - min_wi)
            d["end_word_index"] = max(0, int(s.end_word_index) - min_wi)
            shifted_scenes.append(d)

        chunk_words = []
        for w in raw_words[min_wi : max_wi + 1]:
            wd = dict(w)
            wd["start"] = max(0.0, round(float(wd.get("start", 0.0)) - t0, 3))
            wd["end"] = max(0.0, round(float(wd.get("end", 0.0)) - t0, 3))
            chunk_words.append(wd)

        chunk_narr = {
            "text": " ".join(w.get("word", "") for w in chunk_words),
            "duration_seconds": round(t1 - t0, 3),
            "words": chunk_words,
        }
        chunk_jobs.append(
            {
                "chunk_idx": k,
                "proj_dir": str(proj_dir),
                "audio_filename": tl["audio_filename"],
                "t0": t0,
                "t1": t1,
                "style_id": tl.get("style_id", ""),
                "language": tl.get("language", "en"),
                "narrator_preset": tl.get("narrator_preset", "none"),
                "scenes": shifted_scenes,
                "narration": chunk_narr,
            }
        )

    print(f"[L4 FAN-OUT] Rendering {len(scenes)} scenes across {len(chunk_jobs)} parallel L4 GPU workers...", flush=True)
    _set_status(project_id, "l4_render", f"Rendering {len(scenes)} scenes across {len(chunk_jobs)} parallel L4 GPUs...", 0, 100)
    chunk_results = sorted(list(render_chunk_l4.map(chunk_jobs)), key=lambda r: r["chunk_idx"])

    projects_volume.reload()
    _set_status(project_id, "concat", "Concatenating 4 L4 chunks into final_video.mp4...", 95, 100)
    concat_txt = proj_dir / "chunks" / "concat_chunks.txt"
    with open(concat_txt, "w", encoding="utf-8") as f:
        for cr in chunk_results:
            f.write(f"file '{Path(cr['path']).name}'\n")

    out_mp4 = proj_dir / "final_video.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error",
            "-f", "concat", "-safe", "0", "-i", str(concat_txt),
            "-c", "copy", "-movflags", "+faststart",
            str(out_mp4),
        ],
        check=True,
    )
    projects_volume.commit()

    _set_status(project_id, "done", f"final_video.mp4 ready ({round(out_mp4.stat().st_size / (1024 * 1024), 2)} MB)", 100, 100)
    video_url = f"{PUBLIC_BASE_URL}/api/v1/cloud-files/{project_id}/final_video.mp4"
    return {
        "project_id": project_id,
        "video_url": video_url,
        "size_mb": round(out_mp4.stat().st_size / (1024 * 1024), 2),
        "images_bound": img_cursor,
        "l4_workers_used": len(chunk_jobs),
    }


@app.function(
    gpu="L4",
    cpu=4.0,
    memory=4096,
    timeout=120,
)
def smoke_test_gpu() -> Dict[str, Any]:
    """Quick smoke check on the L4 GPU container."""
    smi = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"], capture_output=True, text=True, check=False)
    enc = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, check=False)
    return {
        "gpu": (smi.stdout or smi.stderr or "").strip(),
        "has_nvenc": "h264_nvenc" in (enc.stdout or ""),
        "ffmpeg_ok": enc.returncode == 0,
    }
