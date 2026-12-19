"""
Inter-paragraph silence trimmer for TTS narration audio.

Normalizes silence gaps between consecutive spoken words down to `<= max_gap`
(default 0.35s) using FFmpeg and shifts all subsequent word timestamps in
`NarrationData` by the exact trimmed offset so audio, subtitles, and cuts
stay perfectly aligned.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Tuple

from app.models.timeline import NarrationData, WordTimestamp


def find_silence_trims(narration: NarrationData, max_gap: float = 0.35) -> List[Tuple[float, float]]:
    """Returns list of `(keep_start, keep_end)` audio segments after capping inter-word silences at `max_gap`."""
    words = list(narration.words or [])
    if not words:
        return [(0.0, float(narration.duration_seconds))]
    segments: List[Tuple[float, float]] = []
    seg_start = 0.0
    for i in range(len(words) - 1):
        w_end = float(words[i].end)
        next_start = float(words[i + 1].start)
        gap = next_start - w_end
        if gap > max_gap + 0.02:
            # Keep half of max_gap after word and half before next word
            pad = max_gap * 0.5
            cut_end = min(next_start, w_end + pad)
            cut_next_start = max(cut_end, next_start - pad)
            if cut_end > seg_start:
                segments.append((round(seg_start, 3), round(cut_end, 3)))
            seg_start = cut_next_start
    total_end = max(float(narration.duration_seconds), float(words[-1].end))
    if total_end > seg_start:
        segments.append((round(seg_start, 3), round(total_end, 3)))
    return segments


def trim_inter_paragraph_silence(
    audio_path: str,
    narration: NarrationData,
    output_audio_path: str,
    max_gap: float = 0.35,
) -> Tuple[str, NarrationData, float]:
    """
    Trims inter-word/paragraph silence > `max_gap` down to `max_gap` in both
    the audio file and word timestamps. Returns `(out_audio, new_narration, seconds_trimmed)`.
    """
    segments = find_silence_trims(narration, max_gap=max_gap)
    if len(segments) <= 1:
        return audio_path, narration, 0.0

    # Shift word timestamps by exact cumulative trimmed duration
    new_words: List[WordTimestamp] = []
    trimmed_total = 0.0
    seg_offsets: List[Tuple[float, float, float]] = []  # (orig_start, orig_end, new_start)
    cur_new_t = 0.0
    for st, en in segments:
        seg_offsets.append((st, en, cur_new_t))
        cur_new_t += (en - st)
    orig_total = float(narration.duration_seconds)
    trimmed_total = round(max(0.0, orig_total - cur_new_t), 3)

    for w in narration.words:
        w_st, w_en = float(w.start), float(w.end)
        # Find segment containing w_st
        mapped_st, mapped_en = w_st, w_en
        for ost, oen, nst in seg_offsets:
            if ost - 0.05 <= w_st <= oen + 0.05:
                delta = nst - ost
                mapped_st = max(0.0, round(w_st + delta, 3))
                mapped_en = max(mapped_st + 0.01, round(w_en + delta, 3))
                break
        new_words.append(WordTimestamp(word=w.word, start=mapped_st, end=mapped_en, index=w.index))

    new_narration = NarrationData(
        duration_seconds=round(cur_new_t, 3),
        words=new_words,
        transcript=narration.transcript,
        alignment_engine=narration.alignment_engine,
        audio_file=Path(output_audio_path).name,
    )

    # Build FFmpeg atrim + concat filtergraph
    fc_parts = []
    concat_inputs = []
    for idx, (st, en) in enumerate(segments):
        fc_parts.append(f"[0:a]atrim=start={st:.3f}:end={en:.3f},asetpts=PTS-STARTPTS[a{idx}]")
        concat_inputs.append(f"[a{idx}]")
    fc_parts.append(f"{''.join(concat_inputs)}concat=n={len(segments)}:v=0:a=1[aout]")

    out_p = Path(output_audio_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-i", str(audio_path),
        "-filter_complex", ";".join(fc_parts),
        "-map", "[aout]",
        "-c:a", "libmp3lame", "-q:a", "2",
        str(out_p),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    return str(out_p.resolve()), new_narration, trimmed_total
