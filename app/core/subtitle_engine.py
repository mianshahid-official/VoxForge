"""
Advanced SubStation Alpha (ASS) and SRT subtitle generation engine with word-level karaoke timing.

Rules enforced:
- Subtitles render on EVERY visual type (stills, maps, cards) unless a scene explicitly
  sets `show_subtitles=False`.
- A subtitle chunk NEVER outlives its last spoken word by more than 0.30s.
- Chunking NEVER splits a number or separates a number from its immediate unit
  (e.g. '18,000 miles', '$16,000', '12,000 Chinese', '80 percent', ',000').
"""
import re
from pathlib import Path
from typing import List, Optional, Any
from app.models.timeline import NarrationData, WordTimestamp
from app.models.video_config import SubtitleConfig, SubtitlePreset

_NUM_UNIT_WORDS = {
    "percent", "hundred", "thousand", "million", "billion", "miles", "mile",
    "feet", "foot", "inches", "inch", "days", "day", "months", "month",
    "years", "year", "hours", "hour", "acres", "spikes", "tunnels", "workers",
    "dollars", "per", "prozent", "milliarden", "millionen",
}


class SubtitleEngine:
    """Generates styled ASS and SRT subtitle files from word timestamps."""

    @staticmethod
    def _hex_to_ass_color(hex_str: str) -> str:
        clean = hex_str.lstrip("#")
        if len(clean) != 6:
            return "&H00FFFFFF"
        r, g, b = clean[0:2], clean[2:4], clean[4:6]
        return f"&H00{b}{g}{r}".upper()

    @staticmethod
    def _format_ass_time(seconds: float) -> str:
        seconds = max(0.0, float(seconds))
        hours = int(seconds // 3600)
        mins = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        centis = int(round((seconds - int(seconds)) * 100))
        if centis >= 100:
            centis = 99
        return f"{hours}:{mins:02d}:{secs:02d}.{centis:02d}"

    @staticmethod
    def _format_srt_time(seconds: float) -> str:
        seconds = max(0.0, float(seconds))
        hours = int(seconds // 3600)
        mins = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int(round((seconds - int(seconds)) * 1000))
        if millis >= 1000:
            millis = 999
        return f"{hours:02d}:{mins:02d}:{secs:02d},{millis:03d}"

    @staticmethod
    def _escape_ass_text(text: str) -> str:
        return (text or "").replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}").replace("\n", " ")

    @staticmethod
    def _subtitles_disabled_at(scenes: Optional[List[Any]], t_mid: float) -> bool:
        """Returns True ONLY if a scene explicitly sets show_subtitles=False."""
        if not scenes:
            return False
        for sc in scenes:
            st = float(getattr(sc, "start", 0.0))
            en = float(getattr(sc, "end", 0.0))
            if st <= t_mid <= en:
                return getattr(sc, "show_subtitles", True) is False
        return False

    @staticmethod
    def _merge_split_number_tokens(words: List[WordTimestamp]) -> List[WordTimestamp]:
        """Merges tokens accidentally split inside a number (e.g. '18' + ',000' -> '18,000', '$' + '16,000' -> '$16,000')."""
        merged: List[WordTimestamp] = []
        for w in words:
            tok = (w.word or "").strip()
            if not tok:
                continue
            if merged:
                prev = merged[-1]
                prev_tok = prev.word
                is_comma_cont = bool(re.match(r"^,\d+", tok)) and bool(re.search(r"\d$", prev_tok))
                is_dot_cont = bool(re.match(r"^\.\d+", tok)) and bool(re.search(r"\d$", prev_tok))
                is_currency_lead = prev_tok in ("$", "€", "£") and bool(re.match(r"^\d", tok))
                if is_comma_cont or is_dot_cont or is_currency_lead:
                    merged[-1] = WordTimestamp(
                        word=f"{prev_tok}{tok}",
                        start=prev.start,
                        end=max(prev.end, w.end),
                        index=prev.index,
                    )
                    continue
            merged.append(WordTimestamp(word=tok, start=float(w.start), end=float(w.end), index=w.index))
        return merged

    @classmethod
    def _group_words_protecting_numbers(
        cls,
        words: List[WordTimestamp],
        chunk_size: int,
        scenes: Optional[List[Any]] = None,
    ) -> List[List[WordTimestamp]]:
        """
        Groups words into chunks while:
        - never splitting a number from its immediate unit (e.g. '18,000 miles'),
        - never bridging across a large silence gap (> 0.6s),
        - breaking cleanly on sentence boundaries.
        """
        chunks: List[List[WordTimestamp]] = []
        curr: List[WordTimestamp] = []
        for idx, w in enumerate(words):
            if curr:
                gap = float(w.start) - float(curr[-1].end)
                prev_clean = re.sub(r"[^a-zA-Z0-9$%]", "", curr[-1].word).lower()
                curr_clean = re.sub(r"[^a-zA-Z0-9$%]", "", w.word).lower()
                prev_is_num = bool(re.search(r"\d", prev_clean))
                curr_is_unit = curr_clean in _NUM_UNIT_WORDS
                must_keep_together = prev_is_num and (curr_is_unit or bool(re.match(r"^,\d+", w.word)))

                sentence_end = curr[-1].word.rstrip().endswith((".", "!", "?"))
                if not must_keep_together and (len(curr) >= chunk_size or gap > 0.6 or sentence_end):
                    chunks.append(curr)
                    curr = []
            curr.append(w)
        if curr:
            chunks.append(curr)
        return chunks

    @classmethod
    def generate_ass_subtitles(
        cls,
        narration: NarrationData,
        output_ass_path: str,
        config: Optional[SubtitleConfig] = None,
        words_per_line: int = 5,
        target_w: int = 1920,
        target_h: int = 1080,
        scenes: Optional[List[Any]] = None,
        language: str = "en",
    ) -> str:
        """
        Generates an Advanced SubStation Alpha (.ass) file with word-by-word karaoke highlight timing.
        Renders on every visual type unless `show_subtitles=False` for that scene.
        """
        cfg = config or SubtitleConfig()
        out_p = Path(output_ass_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)

        if cfg.is_karaoke:
            primary_ass = cls._hex_to_ass_color(cfg.highlight_color_hex)
            secondary_ass = cls._hex_to_ass_color(cfg.primary_color_hex)
        else:
            primary_ass = cls._hex_to_ass_color(cfg.primary_color_hex)
            secondary_ass = cls._hex_to_ass_color(cfg.highlight_color_hex)
        outline_ass = cls._hex_to_ass_color(cfg.outline_color_hex)

        is_bold = -1 if cfg.preset in (
            SubtitlePreset.HORMOZI_KARAOKE,
            SubtitlePreset.MRBEAST_BOLD,
            SubtitlePreset.NEON_CYBERPUNK,
            SubtitlePreset.TIKTOK_POP,
            SubtitlePreset.RETRO_SYNTHWAVE,
            SubtitlePreset.DOCUMENTARY_TOP,
        ) else 0

        border_style = 3 if cfg.preset == SubtitlePreset.BOXED_DARK else 1

        effective_font_size = cfg.font_size
        if effective_font_size < 40:
            effective_font_size = int(round(effective_font_size * 1.8))
        if (language or "en").lower().startswith("de"):
            effective_font_size = int(round(effective_font_size * 0.90))
        effective_font_size = max(42, min(effective_font_size, 96))

        raw_font = (cfg.font_name or "Arial").split(",")[0].strip()
        font_family = raw_font if raw_font else "Arial"

        res_x = max(720, target_w)
        res_y = max(480, target_h)
        effective_margin_v = int(round(cfg.margin_v * (res_y / 1080.0)))

        header = f"""[Script Info]
Title: PromptBeast Subtitles
ScriptType: v4.00+
WrapStyle: 0
ScaledBorderAndShadow: yes
YCbCr Matrix: TV.709
PlayResX: {res_x}
PlayResY: {res_y}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_family},{effective_font_size},{primary_ass},{secondary_ass},{outline_ass},&H80000000,{is_bold},0,0,0,100,100,0,0,{border_style},{max(2, cfg.outline_width)},{cfg.shadow_depth},{cfg.alignment},20,20,{effective_margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""

        events: List[str] = []
        raw_words = list(narration.words or [])
        words = cls._merge_split_number_tokens(raw_words)
        if scenes and words:
            words = [w for w in words if not cls._subtitles_disabled_at(scenes, (w.start + w.end) * 0.5)]
        if not words:
            out_p.write_text(header, encoding="utf-8")
            return str(out_p.resolve())

        is_de = (language or "en").lower().startswith("de")
        chunk_size = (2 if is_de else 3) if cfg.is_karaoke else (min(3, words_per_line) if is_de else words_per_line)
        chunks = cls._group_words_protecting_numbers(words, chunk_size, scenes=scenes)

        for chunk in chunks:
            chunk_max_end = chunk[-1].end + 0.30
            if cfg.is_karaoke:
                for target_idx, active_w in enumerate(chunk):
                    w_start = active_w.start
                    w_end = active_w.end
                    if target_idx + 1 < len(chunk):
                        next_start = chunk[target_idx + 1].start
                        if next_start > w_start:
                            w_end = min(next_start, max(w_end, next_start - 0.02))
                    # Never outlive the word by > 0.30s
                    w_end = min(w_end, active_w.end + 0.30, chunk_max_end)
                    if w_end <= w_start:
                        w_end = min(w_start + 0.15, active_w.end + 0.30)

                    base_bord = max(2, cfg.outline_width)
                    word_tokens = []
                    for w_i, w in enumerate(chunk):
                        w_text = cls._escape_ass_text(w.word)
                        if is_bold:
                            w_text = w_text.upper()
                        if w_i == target_idx:
                            word_tokens.append(f"{{\\c{primary_ass}\\bord{base_bord + 2}}}{w_text}{{\\c{secondary_ass}\\bord{base_bord}}}")
                        else:
                            word_tokens.append(f"{{\\c{secondary_ass}\\bord{base_bord}}}{w_text}")

                    line_text = " ".join(word_tokens)
                    events.append(
                        f"Dialogue: 0,{cls._format_ass_time(w_start)},{cls._format_ass_time(w_end)},Default,,0,0,0,,{line_text}"
                    )
            else:
                line_start = chunk[0].start
                line_end = min(chunk[-1].end + 0.15, chunk_max_end)
                line_text = " ".join(cls._escape_ass_text(w.word) for w in chunk)
                events.append(
                    f"Dialogue: 0,{cls._format_ass_time(line_start)},{cls._format_ass_time(line_end)},Default,,0,0,0,,{line_text}"
                )

        out_p.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
        return str(out_p.resolve())

    @classmethod
    def synthesize_narration_from_scenes(cls, scenes: List[Any]) -> NarrationData:
        words: List[WordTimestamp] = []
        full_text_parts: List[str] = []

        for sc in scenes:
            raw_text = (getattr(sc, "narration_excerpt", "") or getattr(sc, "visual_subject", "") or "").strip()
            cleaned = re.sub(r'[\r\n"]+', " ", raw_text).strip()
            tokens = [t for t in cleaned.split() if t]
            if not tokens:
                continue
            full_text_parts.append(cleaned)
            start_t = float(getattr(sc, "start", 0.0))
            end_t = float(getattr(sc, "end", start_t + 4.0))
            dur = max(0.4, end_t - start_t)
            word_dur = dur / float(len(tokens))
            for idx, token in enumerate(tokens):
                w_start = round(start_t + (idx * word_dur), 2)
                w_end = round(start_t + ((idx + 1) * word_dur), 2)
                words.append(WordTimestamp(word=token, start=w_start, end=w_end))

        total_dur = max([float(getattr(sc, "end", 0.0)) for sc in scenes], default=0.0) if scenes else 0.0
        return NarrationData(
            transcript=" ".join(full_text_parts),
            duration_seconds=total_dur,
            words=words,
        )

    @classmethod
    def generate_srt_subtitles(
        cls,
        narration: NarrationData,
        output_srt_path: str,
        words_per_line: int = 6,
    ) -> str:
        out_p = Path(output_srt_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        words = cls._merge_split_number_tokens(list(narration.words or []))
        chunks = cls._group_words_protecting_numbers(words, words_per_line)
        lines = []
        for idx, chunk in enumerate(chunks, start=1):
            start_fmt = cls._format_srt_time(chunk[0].start)
            end_fmt = cls._format_srt_time(min(chunk[-1].end + 0.15, chunk[-1].end + 0.30))
            text = " ".join(w.word for w in chunk)
            lines.append(f"{idx}\n{start_fmt} --> {end_fmt}\n{text}\n")
        out_p.write_text("\n".join(lines), encoding="utf-8")
        return str(out_p.resolve())
