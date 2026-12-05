"""
Tier-1 Documentary Effects & Micro-Foley Generator for VideoRenderer.
Implements:
  - #6 Ink Rubber-Stamps & Typewriter Lower Thirds
  - #8 "Photo Pile" Rapid Evidence Stack
  - #12 "Before vs. After" / "Claim vs. Reality" Slider Wipe
  - #16 Magnesium Flashbulb & Shutter Transitions
  - #7 Global Cohesion & Synthesized Micro-Foley SFX
"""
import math
import random
import re
import struct
import wave
from pathlib import Path
from typing import List, Optional, Tuple
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.models.scene import VisualScene

_RE_STAMP_KEYWORDS = re.compile(
    r"\b(martial law|bankrupt|independence|revolution|assassination|collapsed|declassified|emergency|crisis|miracle)\b",
    re.I,
)
_RE_YEAR = re.compile(r"\b(1[789]\d{2}|20[0-2]\d)\b")
_RE_SLIDER_CONTRAST = re.compile(
    r"\b(traded places|versus|vs\.?|whereas|opposite|before and after|compared to|meanwhile|instead)\b",
    re.I,
)


def detect_stamp_cue(scene: VisualScene, exact_dur: float) -> Optional[Tuple[str, bool]]:
    """
    Returns (label_text, is_rubber_stamp) if the scene merits a #6 Ink Rubber-Stamp
    or Typewriter Lower Third, else None.
    """
    text = f"{scene.visual_subject} {scene.narration_excerpt}"
    m = _RE_STAMP_KEYWORDS.search(text)
    if m and exact_dur >= 2.8:
        return (m.group(1).upper(), True)
    ym = _RE_YEAR.search(text)
    if ym and exact_dur >= 3.2:
        return (ym.group(1), False)
    if exact_dur >= 5.5 and scene.visual_subject:
        short = " ".join(scene.visual_subject.split()[:4]).upper()
        return (short, False)
    return None


def create_stamp_or_lower_third_png(
    text: str,
    out_path: Path,
    is_rubber_stamp: bool,
    target_w: int,
    target_h: int,
) -> Path:
    """Generates a transparent PNG for either a tilted crimson rubber stamp or a sepia typewriter lower third."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGBA", (target_w, target_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    font_size = max(24, int(target_h * (0.042 if is_rubber_stamp else 0.026)))
    try:
        font = ImageFont.truetype("courbd.ttf" if is_rubber_stamp else "cour.ttf", font_size)
    except Exception:
        try:
            font = ImageFont.truetype("arial.ttf", font_size)
        except Exception:
            font = ImageFont.load_default()

    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    pad_x = int(font_size * 0.65)
    pad_y = int(font_size * 0.35)

    if is_rubber_stamp:
        box_w = tw + pad_x * 2
        box_h = th + pad_y * 2
        stamp_img = Image.new("RGBA", (box_w + 16, box_h + 16), (0, 0, 0, 0))
        sd = ImageDraw.Draw(stamp_img)
        crimson = (185, 28, 28, 220)
        sd.rounded_rectangle([8, 8, box_w + 8, box_h + 8], radius=6, outline=crimson, width=max(3, font_size // 8), fill=(185, 28, 28, 24))
        sd.text((8 + pad_x, 8 + pad_y - bbox[1]), text, font=font, fill=crimson)
        rotated = stamp_img.rotate(8, expand=True, resample=Image.Resampling.BICUBIC)
        px = max(20, target_w - rotated.width - int(target_w * 0.06))
        py = int(target_h * 0.08)
        img.alpha_composite(rotated, (px, py))
    else:
        box_w = tw + pad_x * 2
        box_h = th + pad_y * 2
        px = int(target_w * 0.05)
        py = target_h - box_h - int(target_h * 0.09)
        draw.rectangle([px, py, px + box_w, py + box_h], fill=(24, 18, 13, 210), outline=(180, 148, 102, 220), width=2)
        draw.text((px + pad_x, py + pad_y - bbox[1]), text, font=font, fill=(239, 226, 198, 245))

    img.save(out_path, "PNG")
    return out_path


def build_photo_pile_image(
    image_paths: List[str],
    out_path: Path,
    target_w: int,
    target_h: int,
    seed: int = 1,
) -> Path:
    """
    #8 "Photo Pile" Rapid Evidence Stack:
    Composites up to 3 consecutive photos onto a dark archival desk at slight tilts
    with soft drop shadows so rapid sequences feel like physical evidence stacking up.
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas = Image.new("RGBA", (target_w, target_h), (16, 13, 11, 255))
    rng = random.Random(seed)

    recent = image_paths[-3:]
    card_w = int(target_w * 0.72)
    card_h = int(target_h * 0.72)

    for idx, p_str in enumerate(recent):
        try:
            src = Image.open(p_str).convert("RGBA")
        except Exception:
            continue
        src.thumbnail((card_w, card_h), Image.Resampling.LANCZOS)
        angle = (-4.5 + idx * 3.8) + rng.uniform(-1.5, 1.5)
        if idx == len(recent) - 1:
            angle = rng.choice([-2.5, 2.5])

        # Add paper border
        bordered = Image.new("RGBA", (src.width + 16, src.height + 16), (235, 224, 200, 255))
        bordered.paste(src, (8, 8))

        # Drop shadow
        shadow = Image.new("RGBA", (bordered.width + 32, bordered.height + 32), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        sd.rectangle([16, 16, bordered.width + 16, bordered.height + 16], fill=(0, 0, 0, 165))
        shadow = shadow.filter(ImageFilter.GaussianBlur(10))

        rot_shadow = shadow.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)
        rot_card = bordered.rotate(angle, expand=True, resample=Image.Resampling.BICUBIC)

        offset_x = int((idx - (len(recent) - 1) * 0.5) * target_w * 0.045)
        offset_y = int((idx - (len(recent) - 1) * 0.5) * target_h * 0.03)
        cx = (target_w - rot_card.width) // 2 + offset_x
        cy = (target_h - rot_card.height) // 2 + offset_y
        sx = (target_w - rot_shadow.width) // 2 + offset_x + 6
        sy = (target_h - rot_shadow.height) // 2 + offset_y + 10

        canvas.alpha_composite(rot_shadow, (max(0, sx), max(0, sy)))
        canvas.alpha_composite(rot_card, (max(0, cx), max(0, cy)))

    canvas.convert("RGB").save(out_path, "JPEG", quality=92)
    return out_path


def is_slider_wipe_scene(scene: VisualScene, prev_asset_kind: Optional[str], exact_dur: float) -> bool:
    """#12 Before vs. After / Claim vs. Reality slider wipe trigger."""
    if prev_asset_kind != "image" or exact_dur < 2.2:
        return False
    text = f"{scene.visual_subject} {scene.narration_excerpt}"
    return bool(_RE_SLIDER_CONTRAST.search(text))


def build_foley_wav(
    events: List[Tuple[float, str]],
    total_duration: float,
    out_wav: Path,
    sample_rate: int = 24000,
) -> Path:
    """
    #7 Automated Micro-Foley SFX Track (pure Python wave synthesis):
      - Subtle continuous archival room tone / vinyl crackle bed (-34dB)
      - 'parchment': soft filtered noise swell (0.22s) for maps & documents
      - 'shutter': crisp mechanical transient (0.06s) for flash cuts & stamps
    """
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    n_samples = max(sample_rate, int(round(total_duration * sample_rate)))
    buf = [0.0] * n_samples
    rng = random.Random(42)

    # Subtle room-tone bed + rare soft vinyl ticks
    lp = 0.0
    for i in range(n_samples):
        white = rng.uniform(-1.0, 1.0)
        lp = 0.92 * lp + 0.08 * white
        tick = rng.uniform(-0.08, 0.08) if rng.random() < 0.00018 else 0.0
        buf[i] = lp * 0.014 + tick

    for ts, kind in events:
        start_idx = int(round(ts * sample_rate))
        if start_idx < 0 or start_idx >= n_samples:
            continue
        if kind == "parchment":
            dur_s = int(0.22 * sample_rate)
            p_lp = 0.0
            for j in range(dur_s):
                idx = start_idx + j
                if idx >= n_samples:
                    break
                env = math.sin(math.pi * (j / dur_s))
                p_lp = 0.78 * p_lp + 0.22 * rng.uniform(-1.0, 1.0)
                buf[idx] += p_lp * env * 0.16
        elif kind == "shutter" or kind == "tick":
            dur_s = int(0.06 * sample_rate)
            for j in range(dur_s):
                idx = start_idx + j
                if idx >= n_samples:
                    break
                env = math.exp(-j / (0.012 * sample_rate))
                click = math.sin(2.0 * math.pi * 620.0 * (j / sample_rate)) * 0.5 + rng.uniform(-0.5, 0.5)
                buf[idx] += click * env * 0.22
        elif kind == "boom":
            dur_s = int(0.35 * sample_rate)
            for j in range(dur_s):
                idx = start_idx + j
                if idx >= n_samples:
                    break
                env = math.exp(-j / (0.09 * sample_rate))
                thump = math.sin(2.0 * math.pi * (85.0 - 40.0 * (j / dur_s)) * (j / sample_rate))
                buf[idx] += thump * env * 0.28
        elif kind in ("alert", "ring_ping", "heartbeat"):
            freq = 880.0 if kind == "ring_ping" else (520.0 if kind == "alert" else 75.0)
            dur_s = int(0.18 * sample_rate)
            for j in range(dur_s):
                idx = start_idx + j
                if idx >= n_samples:
                    break
                env = math.exp(-j / (0.05 * sample_rate))
                buf[idx] += math.sin(2.0 * math.pi * freq * (j / sample_rate)) * env * 0.18

    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        pcm = bytearray()
        for s in buf:
            clamped = max(-0.98, min(0.98, s))
            pcm.extend(struct.pack("<h", int(clamped * 32767)))
        wf.writeframes(bytes(pcm))

    return out_wav
