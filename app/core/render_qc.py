"""
Post-render frame QC helpers:
- Detects near-identical held/frozen frame stretches (>2.0s) in rendered MP4 clips.
- Verifies consecutive visuals never reuse the same asset file.
- Verifies rendered shot duration matches plan duration within 0.2s.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict, List


def detect_frozen_frame_stretches(
    video_path: str,
    max_frozen_sec: float = 2.0,
    noise_db: float = -50.0,
) -> List[Dict[str, float]]:
    """
    Runs FFmpeg `freezedetect` on `video_path` and returns every stretch lasting
    longer than `max_frozen_sec`.
    """
    vp = Path(video_path)
    if not vp.is_file():
        return []
    cmd = [
        "ffmpeg", "-i", str(vp),
        "-vf", f"freezedetect=n={noise_db}dB:d={max_frozen_sec:.2f}",
        "-map", "0:v:0", "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, errors="replace")
    stretches: List[Dict[str, float]] = []
    cur_start = None
    for line in (proc.stderr or "").splitlines():
        if "freeze_start:" in line:
            try:
                cur_start = float(line.split("freeze_start:")[-1].strip().split()[0])
            except ValueError:
                cur_start = None
        elif "freeze_duration:" in line:
            try:
                dur = float(line.split("freeze_duration:")[-1].strip().split()[0])
            except ValueError:
                dur = 0.0
            stretches.append({"start": round(cur_start or 0.0, 2), "duration": round(dur, 2)})
            cur_start = None
    return stretches


def check_no_consecutive_asset_reuse(scenes: List[Any]) -> List[str]:
    """Returns violation strings whenever two consecutive visuals share the exact same asset path."""
    errors: List[str] = []
    prev_asset = None
    prev_id = None
    for sc in scenes:
        asset = (
            getattr(sc, "map_video_path", None)
            or getattr(sc, "stickadox_video_path", None)
            or getattr(sc, "motion_video_path", None)
            or getattr(sc, "image_path", None)
        )
        sid = getattr(sc, "scene_id", "?")
        if asset and prev_asset and str(Path(asset).resolve()) == str(Path(prev_asset).resolve()):
            errors.append(
                f"Consecutive visuals '{prev_id}' and '{sid}' share the same asset file: {asset}"
            )
        prev_asset = asset
        prev_id = sid
    return errors


def check_shot_duration_compliance(
    scene_id: str,
    planned_dur: float,
    rendered_dur: float,
    tolerance: float = 0.2,
) -> bool:
    """Returns True if rendered shot length matches planned duration within tolerance (default 0.2s)."""
    return abs(float(rendered_dur) - float(planned_dur)) <= float(tolerance)
