# VoxForge Studio — Project Memory

## Overview
- **Repository:** `https://github.com/mianshahid-official/VoxForge.git` (remote: `voxforge`)
- **Backup Repo (Pre-Stickadox):** `https://github.com/mianshahid-official/pb-with-maps.git` (remote: `pb-with-maps`, commit `5b17f97`)
- **Backup ZIP:** `promptbeast_working_backup_20261205.zip` (local workspace)
- **Active Workspace:** `d:\AntiGravity\ShortStudio\promptbease with map`

## Architecture (4-Modality Documentary & Explainer Engine)
1. **AI Archival & Cinematic Imagery (`cinematic_scene`):**
   - Stage 1 (`stage1_story_intelligence.py`): Production Bibles (`max_tokens=8192` + stack-based JSON recovery).
   - Stage 2 (`stage2_visual_storyboard.py`): Dynamic word-chunked storyboard + style-aware modality tagging (`cinematic_scene`, `tactical_map`, `stickadox_scene`, `historical_document`, `data_counter`, `infographic_chart`).
   - Stage 3 (`stage3_prompt_generation.py`): Parallel Groq + Gemini failover (`15` scenes/batch on Gemini) + Second-Pass QC (`wc < 55` floor, `0.72` duplicate threshold).
2. **Cartography Engine (`tactical_map` — `app/core/map_engine.py`, `app/engines/render_map_scene.mjs`):**
   - Dual engine: `mapcast` (country highlights, `fly` / `zoom-in` / `globe`, data choropleths) + `geomap` (3D tilted camera sweeps, animated arrows, pins, banners).
   - Dedicated Stage 3 Groq Map Director (`MapEngine.direct_map_spec_with_llm()`) + historical country aliases + unknown-country fallback.
3. **Stickadox Procedural Vector Engine (`stickadox_scene` — `app/core/stickadox_engine.py`, `app/engines/stickadox/`):**
   - Ported React 19 + TypeScript + Vite engine with responsive `16:9` / `9:16` / `1:1` full-bleed `Composition.tsx`, pre-built static `dist/` (`npm run build` in `app/engines/stickadox`), and persistent Playwright batch runner `app/engines/render_stickadox_scene.mjs`.
   - Strict Pydantic `StickadoxSceneSpec` enum clamping (14 characters, 10 poses, 7 expressions, 17 environments, 8 templates, 9 HUDs).
   - Real voiceover lip-sync via relative word timestamps from `speech.json` (`NarrationData.words`), style-aware archival grading (`century_old_photograph`), and SHA-256 caching.
4. **Tier-1 Documentary Motion & FFmpeg Post-Processing (`app/core/motion_engine.py`, `app/core/doc_effects.py`, `app/core/video_renderer.py`):**
   - Playwright motion clips: `#1 Document Highlighter`, `#9 Redacted / Declassified Reveal`, `#5 Animated Stat Counters & Timelines`.
   - FFmpeg + Pillow effects: `#6 Ink Rubber-Stamps & Typewriter Lower Thirds`, `#8 Photo Pile`, `#12 Before/After Slider Wipe`, `#16 Magnesium Flashbulb Transitions`, and `#7 Global 16mm Grain + Synthesized Micro-Foley SFX` (including Stickadox `boom`, `alert`, `tick`, `ring_ping`, `heartbeat`).
5. **Unified `VisualScene` Contract & Studio UI:**
   - `VisualScene` (`app/models/scene.py`) exposes `is_map_scene`, `is_motion_scene`, `is_stickadox_scene`, `needs_image_prompt`, and `rendered_video_path`.
   - Studio `PromptCardWidget` (`app/ui/widgets/prompt_grid.py`) supports a 3-way **`IMAGE` ↔ `MAP` ↔ `ANIMATION`** toggle + **`▶ Play`** preview and three live progress bars (`[PROMPTS]`, `[MAP]`, `[ANIM]`).
   - Stage 2 (`stage2_visual_storyboard.py`) guarantees an animated opening hook (`stickadox_scene` or `tactical_map`) within the first 3 scenes (`#001–#003`).

## Latest Verified Test Run (2026-12-06)
- `npm run build` in `app/engines/stickadox` -> `dist/assets/render-D3ZWwB1l.js` built cleanly in 4.23s (`VerdictCards`, `CaseFileDossier`, `archive_grade` sepia parchment).
- `python -m pytest tests/test_stickadox_pipeline.py -q` -> **6 passed in 24.19s** (including strict narration-matched `timeBadge` grounding and `StatBar` readout extraction).
- **Free-form LLM HTML/SVG Animation Mode (`MotionGraphicsEngine.direct_custom_html_with_llm` + Automated Static & Rendered-MP4 Visual QC Repair Loop + 4-worker parallel `render_motion_scene.mjs` + `SubtitleEngine` still-image-only filtering):**
  - Regenerated all 22 `stickadox_v4` clips (`21` bespoke HTML/SVG passing automated visual QC + `1` clean MapEngine flight route for `#001`) in `projects/east_asia_1960_test/stickadox_v4`.
- **Real 33.8-min Story Run (`projects/east_asia_1960_test`):** 451/451 scenes bound (`missing_count: 0`), `final_video.mp4` rendered cleanly (**395.9 MB**, `2027.3s`).
- **Map Color-Flash Fix & Full Stage 3 Parallelization (2026-12-06):**
  - `app/engines/geomap/js/screenfx.js` & `app/engines/render_map_scene.mjs`: `oldfilm` effect now applies at full strength from frame 0 (`instant: true`, bypassing the 0.3s fade-in ramp and `tm.alpha` fade-out) so `geomap` clips never flash modern blue/green before snapping to archival sepia.
  - `app/engines/render_map_scene.mjs`: 3-worker parallel render pool (`MAP_RENDER_CONCURRENCY`, default `3`) with async `spawn` FFmpeg post-grading and collision-free temp filenames.
  - `backend/pipeline/stage3_prompt_generation.py`: `_run_map_pipeline()` runs maps (including parallel `MapEngine.direct_map_spec_with_llm`), motion, custom HTML/SVG + QC repair, and overlays concurrently (`ThreadPoolExecutor(max_workers=4)`); `_run_image_pipeline()` runs Gemini batches in parallel (`max_workers=3`, including Gemini failover).
  - Verified: `node --check` on `render_map_scene.mjs` & `screenfx.js` + `python -m pytest tests/test_map_pipeline.py tests/test_core_fixes.py tests/test_stickadox_pipeline.py -q` -> **62 passed in 56.02s**.
  - **Completed 50/50 Story Run (`projects/italy_spain_1913_5050`):** `531` scenes (`265` still images, `266` sole-animation scenes: `51` maps, `134` custom HTML/SVG Stickadox clips + 4 QC repairs, `81` sole motion clips), `346` still images extracted into `projects/italy_spain_1913_5050/images/`.
  - **Motion Scenes Upgraded to Free-Form Custom HTML/SVG (`stage3_prompt_generation.py`, `render_motion_scene.mjs`):** `_do_motion()` and `_do_stick()` now share `_run_custom_html_scenes()`, so `historical_document`, `data_counter`, and `infographic_chart` scenes also get bespoke narration-matched HTML/SVG animations + 2-stage Visual QC repair. `render_motion_scene.mjs` now captures opaque frames as `jpeg` (`quality: 92` -> `-vcodec mjpeg`) across `6` workers (`MOTION_RENDER_CONCURRENCY`) instead of lossless PNGs across 4 workers. Verified `pytest tests/test_core_fixes.py tests/test_stickadox_pipeline.py -q` -> **45 passed in 13.38s**, and regenerated all `81` sole-motion clips in `projects/italy_spain_1913_5050/motion` in **12m 56s** (`2` static clips `#007` & `#497` auto-repaired by Visual QC).
  - **UI Updated for Animation Mix & Motion Clips (`app/models/project.py`, `backend/pipeline/orchestrator.py`, `app/ui/main_window.py`, `app/ui/widgets/prompt_grid.py`):** Added `ProjectConfig.animation_ratio` + `Mix` dropdown in `MainWindow` (`Auto`, `50/50`, `70/30`, `30/70`, `100% Animated`) wired through `PipelineOrchestrator.run_stage2()`, and updated `PromptCardWidget` to show `▶ Play` and missing-file status for `motion_video_path` scenes. Verified `UI imports OK` + `pytest tests/test_core_fixes.py tests/test_stickadox_pipeline.py -q` -> **45 passed in 14.99s**.
  - **README & GitHub Push (`voxforge` / `main`):** Created full `README.md` referencing `assets/App Preview.png` and pushed clean code (no videos/zips) to `https://github.com/mianshahid-official/VoxForge.git`.
  - **Windows Batch Launchers (`install.bat`, `run.bat`, `update.bat`):** Created `install.bat` for fresh PCs (checks Python/Node/FFmpeg, creates `.venv`, installs `requirements.txt`, `mapcast` + Playwright Chromium, builds `stickadox`, copies starter configs), updated `run.bat` to auto-detect `.venv`/`venv` and launch `app\main.py`, and fixed `update.bat` to pull from `VoxForge` (`voxforge`/`origin`) instead of `master-promptbeast`.
  - **API Keys Migrated to `.env`:** Deleted `groq api.txt` and `gemini api.txt`, migrated all `11` Groq + `3` Gemini keys into `.env` (gitignored), added zero-dependency `load_project_dotenv()` in `app/config/settings.py` wired into `SettingsManager`, `GroqEngine`, and `GeminiEngine`. Dry-run verified (`GroqEngine pool: 11`, `GeminiEngine pool: 3`, `DRY RUN PASSED`) and `pytest tests/test_core_fixes.py -q` -> **39 passed in 3.04s**.
  - **Modal Live Progress, Timestamps, Size Tuning & Image Commit Fix:** Updated `scripts/modal_run.py` + `modal-render.bat` to suppress Python 3.14 Modal `DeprecationWarning`s, add `[HH:MM:SS | +MM:SS]` timestamps on every step, poll `voxforge-status` `modal.Dict` via `.spawn()` for real-time progress, and stream downloads with MB/s progress. Tuned `app/core/video_renderer.py` (`noise=alls=2:allf=t`, NVENC `-cq 24 -maxrate 4M -bufsize 8M`, `libx264 -crf 23`) to reduce MP4 size by ~3–4×. Fixed `render_final_video_gpu` in `backend/modal_app.py` to call `projects_volume.commit()` immediately after extracting `images.zip` so all 4 `render_chunk_l4` GPU containers see every extracted image. Re-rendering `If_you_board_a_flight_from_Chi_20261207_113510` on `joybenny444` (`task-2635`).

## Standing Rules
- Update `memory.md` after every user message and every assistant reply.
- Never push `user_settings.json`, `groq api.txt`, `gemini api.txt`, `node_modules/`, or `.zip` backups to GitHub.
