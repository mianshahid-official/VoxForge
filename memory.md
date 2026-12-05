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
   - Studio `PromptCardWidget` (`app/ui/widgets/prompt_grid.py`) supports a 3-way **`IMAGE` ↔ `MAP` ↔ `ANIMATION`** toggle + **`▶ Play`** preview and dual live progress bars (`[PROMPTS]` + `[MAP]`).

## Latest Verified Test Run (2026-12-06)
- `python -m pytest tests/test_stickadox_pipeline.py tests/test_tier1_effects.py tests/test_map_pipeline.py tests/test_core_fixes.py tests/test_4stage_pipeline.py -q` -> **65 passed in 46.36s**.

## Standing Rules
- Update `memory.md` after every user message and every assistant reply.
- Never push `user_settings.json`, `groq api.txt`, `gemini api.txt`, `node_modules/`, or `.zip` backups to GitHub.
