"""
Transparent alpha (`yuva420p` .webm) scholar_historian narrator overlay renderer.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from app.models.timeline import NarrationData

ENGINES_DIR = Path(__file__).resolve().parent.parent / "engines"
HOST_RUNNER = ENGINES_DIR / "render_historian_overlay.mjs"


class HistorianOverlayEngine:
    """Renders a transparent alpha scholar_historian WebM synced to NarrationData."""

    @classmethod
    def is_available(cls) -> bool:
        return HOST_RUNNER.is_file()

    @classmethod
    def render_narrator_overlay(
        cls,
        output_webm: Path,
        duration_sec: float,
        narration: Optional[NarrationData] = None,
        fps: int = 24,
        start_sec: float = 0.0,
        force: bool = False,
    ) -> Optional[str]:
        if not cls.is_available() or duration_sec <= 0.2:
            return None

        output_webm = Path(output_webm)
        output_webm.parent.mkdir(parents=True, exist_ok=True)
        words_payload = (
            [{"start": w.start, "end": w.end} for w in narration.words]
            if narration and narration.words
            else []
        )
        sig_data = json.dumps(
            {"dur": round(duration_sec, 2), "start": round(start_sec, 2), "fps": fps, "words": len(words_payload)},
            sort_keys=True,
        )
        digest = hashlib.sha256(sig_data.encode("utf-8")).hexdigest()[:16]
        hash_file = output_webm.with_suffix(".webm.sha256")
        if not force and output_webm.is_file() and output_webm.stat().st_size > 0 and hash_file.is_file():
            if hash_file.read_text(encoding="utf-8").strip() == digest:
                return str(output_webm)

        speech_tmp: Optional[Path] = None
        try:
            with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
                json.dump({"words": words_payload}, tf)
                speech_tmp = Path(tf.name)

            subprocess.run(
                [
                    "node",
                    str(HOST_RUNNER),
                    str(speech_tmp),
                    str(output_webm),
                    f"{float(duration_sec):.3f}",
                    str(int(fps)),
                    f"{float(start_sec):.3f}",
                ],
                cwd=str(ENGINES_DIR.parent.parent),
                check=True,
            )
            hash_file.write_text(digest, encoding="utf-8")
            return str(output_webm)
        finally:
            if speech_tmp and speech_tmp.exists():
                speech_tmp.unlink(missing_ok=True)
