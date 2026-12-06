# VoxForge Studio

**AI-Powered 4-Modality Documentary & Explainer Video Studio** — transforming scripts and word-timestamped voiceovers into synchronized still imagery prompts, animated historical/tactical maps, bespoke HTML/SVG motion graphics, and final compiled MP4 videos.

![VoxForge Studio Preview](assets/App%20Preview.png)

---

## Key Features

### 1. 4-Stage Story-to-Video Pipeline (`backend/pipeline/`)
- **Stage 1 — Story Intelligence (`stage1_story_intelligence.py`):** Extracts structured Production Bibles (Characters, Environments, Props, Visual Style) with JSON repair recovery for long-form scripts.
- **Stage 2 — Word-Aligned Visual Storyboard (`stage2_visual_storyboard.py`):** Segments narration into dynamic scenes aligned to `speech.json` word timestamps, opens with an animated hook in Scenes `#001–#003`, and supports configurable still-vs-animation ratios (`animation_ratio`: `Auto`, `50% Still / 50% Anim`, `70/30`, `30/70`, `100% Animated`).
- **Stage 3 — Parallel Prompt & Animation Generation (`stage3_prompt_generation.py`):** Runs still-image prompt expansion and all animation engines concurrently, with automatic Groq-to-Gemini failover (`15` scenes/batch on Gemini) and Second-Pass Prompt QC.
- **Stage 4 — Video Compilation (`stage4_rendering.py`, `app/core/video_renderer.py`):** Compiles still images (with subtle alternating Ken Burns motion), map clips, Stickadox/motion clips, transitions, 16mm grain, vignette, and word-synced subtitles into `final_video.mp4`.

### 2. Multi-Engine Visual Modalities
- **Cartography Engine (`tactical_map` — `app/core/map_engine.py`, `app/engines/render_map_scene.mjs`):**
  - Dual-engine rendering: **`mapcast`** (country highlights, `fly` / `zoom-in` / `globe`, data choropleths) and **`geomap`** (3D tilted camera sweeps, animated route arrows, pins, archival banners).
  - Frame-0 archival color consistency (`oldfilm` instant grading) and 3-worker parallel Playwright + async FFmpeg rendering (`MAP_RENDER_CONCURRENCY`).
- **Free-Form LLM HTML/SVG Motion & Stickadox (`app/core/motion_engine.py`, `app/engines/render_motion_scene.mjs`):**
  - Generates bespoke, narration-matched HTML/CSS/SVG animations for `stickadox_scene`, `historical_document`, `data_counter`, and `infographic_chart` scenes.
  - **2-Stage Automated Visual QC & Repair Loop:** Checks both static HTML/SVG structure and rendered MP4 frames (`t=0.2s` vs mid-clip) and automatically repairs blank, clipped, or static clips via LLM before re-rendering.
  - High-speed MJPEG frame capture (`quality: 92`) across `6` parallel Playwright workers (`MOTION_RENDER_CONCURRENCY`).
- **Procedural Stickadox Vector Engine (`app/core/stickadox_engine.py`, `app/engines/stickadox/`):**
  - React 19 + TypeScript + Vite procedural character/template engine (`VerdictCards`, `CaseFileDossier`, `BlueprintHud`, `SideStage`, `EcuReaction`, etc.) with voiceover lip-sync from `speech.json`.
- **Smart Still-Only Subtitles (`app/core/subtitle_engine.py`):**
  - Renders word-timed subtitles on still-image scenes while automatically hiding subtitles on map, Stickadox, and motion animation clips so on-screen graphics stay unobstructed.

### 3. Desktop Studio UI (`app/ui/`)
- Dark-themed PySide6 desktop interface (`app/ui/main_window.py`) with:
  - Visual style matrix & custom style presets
  - **Animation Mix selector** (`Mix: Auto`, `50/50`, `70/30`, `30/70`, `100% Animated`)
  - 3-way per-scene modality toggle (`IMAGE` ↔ `MAP` ↔ `ANIMATION`) + `▶ Play` preview in `PromptCardWidget` (`app/ui/widgets/prompt_grid.py`)
  - Live parallel progress tracking (`[PROMPTS]`, `[MAP]`, `[ANIM]`) and final render tab

---

## Repository Structure

```text
├── app/
│   ├── ai/                  # Gemini & Groq inference engines + key-pool rotation
│   ├── config/              # Settings, presets, and style definitions
│   ├── core/                # MapEngine, MotionGraphicsEngine, StickadoxEngine, SubtitleEngine, VideoRenderer
│   ├── engines/
│   │   ├── geomap/          # 3D MapLibre archival map studio & screen effects
│   │   ├── mapcast/         # Node/Playwright 2D/globe map renderer
│   │   ├── stickadox/       # React 19 + Vite vector animation engine
│   │   ├── render_map_scene.mjs
│   │   ├── render_motion_scene.mjs
│   │   └── render_stickadox_scene.mjs
│   ├── models/              # Pydantic models (VisualScene, ProjectConfig, VideoRenderSettings)
│   └── ui/                  # PySide6 desktop UI & widgets
├── backend/
│   ├── api/                 # FastAPI router & server endpoints
│   └── pipeline/            # Stage 1–4 orchestrator & stage modules
├── assets/
│   ├── App Preview.png      # Studio UI preview
│   └── style_previews/      # Style artwork thumbnails
├── scripts/                 # App & backend launchers, preset generators
└── tests/                   # Pytest suite (pipeline, map, stickadox, effects, subtitles)
```

---

## Quick Start

### Prerequisites
- **Python 3.11+**
- **Node.js 18+** (with Playwright Chromium installed for map/motion rendering)
- **FFmpeg** available on system `PATH`

### Installation (One-Click on Windows)

1. **Clone the repository:**
   ```bash
   git clone https://github.com/mianshahid-official/VoxForge.git
   cd VoxForge
   ```

2. **Run `install.bat` (recommended for a new PC):**
   Double-click `install.bat` (or run it in `cmd`). It automatically:
   - Checks Python 3.11+, Node.js 18+, and FFmpeg
   - Creates `.venv` and installs `requirements.txt`
   - Installs `app/engines/mapcast` + Playwright Chromium
   - Installs and builds `app/engines/stickadox`
   - Creates starter `.env`, `groq api.txt`, and `user_settings.json` from `*.example.*` templates

3. **Configure API keys:**
   Add your Groq / Gemini API keys to `groq api.txt`, `gemini api.txt`, or `.env`.

### Launch & Update
- **Launch Desktop Studio:** Double-click `run.bat` (or run `python app/main.py`)
- **One-Click Updater:** Double-click `update.bat` (pulls latest `VoxForge` changes while preserving your API keys, `user_settings.json`, `.venv`, and `projects/`)
- **FastAPI Backend (Optional):** `python scripts/run_backend.py`

---

## Running Tests

```bash
python -m pytest tests/test_core_fixes.py tests/test_map_pipeline.py tests/test_stickadox_pipeline.py -q
```

---

## License

See [LICENSE](LICENSE) for details.
