"""
Production Map Animation Engine for Script Beanie.
Renders tactical_map scenes into MP4 video clips using app/engines/render_map_scene.mjs
(backed by mapcast for macro geography and Video-GeoMap-Animator for hero 3D/route/chart scenes).
"""
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.models.scene import VisualScene


ENGINES_DIR = Path(__file__).resolve().parent.parent / "engines"
RUNNER_SCRIPT = ENGINES_DIR / "render_map_scene.mjs"
MAPCAST_ENTRY = ENGINES_DIR / "mapcast" / "src" / "render.js"
MAPCAST_MODULES = ENGINES_DIR / "mapcast" / "node_modules"
GEOMAP_ENTRY = ENGINES_DIR / "geomap" / "index.html"


# Compiled word-boundary trigger regexes (prevents false positives like 'ownership' or 'railroaded')
_RE_PIPELINE = re.compile(r"\b(pipeline|pipelines|rail|railway|railroad|corridor|trade route|marched|marching|troop movement|advancing front)\b", re.I)
_RE_BLAST = re.compile(r"\b(explosion|blast|blowout|airstrike|bombardment|detonation|derrick explosion)\b", re.I)
_RE_SHIP = re.compile(r"\b(tanker|oil tanker|warship|cargo ship|naval fleet|steamer|steamship|voyage)\b", re.I)
_RE_CHART = re.compile(r"\b(sovereign wealth fund|pension fund|gdp|trillion|billion|economic ledger|choropleth)\b", re.I)
_RE_INDOOR_PORTRAIT = re.compile(r"\b(close-up|facial expression|desk|office|chandelier|whisper|smiles|tears|eyebrows|sitting at)\b", re.I)


# Heuristic geographic gazetteer for automatic fallback spec inference
KNOWN_PLACES: Dict[str, Tuple[str, Tuple[float, float]]] = {
    "norway": ("Norway", (10.75, 59.91)),
    "oslo": ("Norway", (10.75, 59.91)),
    "scandinavia": ("Norway", (13.0, 62.0)),
    "russia": ("Russia", (37.62, 55.75)),
    "soviet": ("Russia", (37.62, 55.75)),
    "moscow": ("Russia", (37.62, 55.75)),
    "siberia": ("Russia", (73.4, 61.25)),
    "sweden": ("Sweden", (18.06, 59.33)),
    "finland": ("Finland", (24.94, 60.17)),
    "baltic": ("Sweden", (19.5, 58.5)),
    "egypt": ("Egypt", (31.24, 30.04)),
    "suez": ("Egypt", (32.35, 30.58)),
    "france": ("France", (2.35, 48.85)),
    "paris": ("France", (2.35, 48.85)),
    "italy": ("Italy", (12.49, 41.89)),
    "rome": ("Italy", (12.49, 41.89)),
    "greece": ("Greece", (23.72, 37.98)),
    "germany": ("Germany", (13.40, 52.52)),
    "united kingdom": ("United Kingdom", (-0.12, 51.50)),
    "britain": ("United Kingdom", (-0.12, 51.50)),
    "london": ("United Kingdom", (-0.12, 51.50)),
    "india": ("India", (77.21, 28.61)),
    "china": ("China", (116.40, 39.90)),
    "united states": ("United States", (-77.04, 38.90)),
    "saudi arabia": ("Saudi Arabia", (46.67, 24.71)),
    "turkey": ("Turkey", (32.85, 39.93)),
    "ukraine": ("Ukraine", (30.52, 50.45)),
    "poland": ("Poland", (21.01, 52.23)),
    "spain": ("Spain", (-3.70, 40.42)),
    "japan": ("Japan", (139.69, 35.69)),
    "brazil": ("Brazil", (-47.88, -15.79)),
    "botswana": ("Botswana", (24.68, -22.33)),
    "gaborone": ("Botswana", (25.91, -24.65)),
    "kalahari": ("Botswana", (22.0, -23.5)),
    "bechuanaland": ("Botswana", (24.68, -22.33)),
    "zimbabwe": ("Zimbabwe", (29.15, -19.02)),
    "rhodesia": ("Zimbabwe", (31.05, -17.83)),
    "harare": ("Zimbabwe", (31.05, -17.83)),
    "south africa": ("South Africa", (25.0, -29.0)),
    "zululand": ("South Africa", (31.4, -28.3)),
    "limpopo": ("South Africa", (29.4, -22.5)),
    "mafeking": ("South Africa", (25.64, -25.86)),
    "taiwan": ("Taiwan", (120.96, 23.70)),
    "taipei": ("Taiwan", (121.56, 25.03)),
    "hsinchu": ("Taiwan", (120.97, 24.81)),
    "kaohsiung": ("Taiwan", (120.30, 22.63)),
    "formosa": ("Taiwan", (120.96, 23.70)),
    "philippines": ("Philippines", (121.77, 12.88)),
    "manila": ("Philippines", (120.98, 14.60)),
    "luzon": ("Philippines", (121.0, 16.0)),
    "estonia": ("Estonia", (25.01, 58.60)),
    "moldova": ("Moldova", (28.37, 47.41)),
    "vietnam": ("Vietnam", (108.28, 14.06)),
    "malaysia": ("Malaysia", (101.98, 4.21)),
}


class MapEngine:
    """Orchestrates headless map animation rendering for tactical_map scenes."""

    @staticmethod
    def is_available() -> bool:
        """Returns True if Node.js, FFmpeg, mapcast + node_modules, and the runner are available."""
        return (
            shutil.which("node") is not None
            and shutil.which("ffmpeg") is not None
            and RUNNER_SCRIPT.exists()
            and MAPCAST_ENTRY.exists()
            and MAPCAST_MODULES.exists()
        )

    @staticmethod
    def dimensions_for_aspect(aspect_ratio: str = "16:9") -> Tuple[int, int]:
        ar = str(aspect_ratio or "16:9").strip()
        if "9:16" in ar:
            return (720, 1280)
        if "1:1" in ar:
            return (720, 720)
        if "4:5" in ar:
            return (720, 900)
        return (1280, 720)

    @staticmethod
    def _spec_hash(spec: Dict[str, Any]) -> str:
        payload = json.dumps(spec, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    @staticmethod
    def _subprocess_kwargs() -> Dict[str, Any]:
        kw: Dict[str, Any] = {}
        if sys.platform == "win32":
            kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
        return kw

    @staticmethod
    def is_macro_geography_scene(
        text: str,
        map_focus: Optional[List[str]] = None,
        route_endpoints: Optional[List[str]] = None,
    ) -> bool:
        """
        Determines whether a beat genuinely describes macro geography that `mapcast`
        can render cleanly (2+ countries/empires, whole regions, seas, or inter-city routes).
        Rejects single-city landmarks, ditches, walls, gates, breaches, and calendar dates.
        """
        combined = " ".join([str(text or ""), " ".join(map_focus or []), " ".join(route_endpoints or [])]).lower()
        if not combined.strip():
            return False
        # Micro/tactical single-city features or non-geographic concepts that collapse to bad country blobs
        _micro_only = re.compile(
            r"\b(ditch|moat|trench|breach|gate|wall section|rampart|battlement|tower|terrace|corridor|"
            r"tunnel|gallery|siege tower|chain links|third week of|second week of|lack of incoming|"
            r"hopelessness|stalemate|artillery zone|bombardment zone|street|alley|palace|tent)\b",
            re.I,
        )
        # Check how many real known macro countries/regions appear
        matched_macro = {
            cname
            for kw, (cname, _) in KNOWN_PLACES.items()
            if re.search(rf"\b{re.escape(kw)}\b", combined)
        }
        has_macro_cue = bool(
            re.search(
                r"\b(empire|continent|kingdom|republic|nation|country|countries|route|voyage|trade route|"
                r"expansion|territory|territories|border|sea|ocean|strait|peninsula|balkans|anatolia|"
                r"mediterranean|europe|asia|africa|americas|peloponnese|across the|radiating from)\b",
                combined,
                re.I,
            )
        )
        if len(route_endpoints or []) >= 2:
            return True
        if len(matched_macro) >= 2:
            return True
        if _micro_only.search(combined) and len(matched_macro) < 2:
            return False
        if len(map_focus or []) >= 2:
            return True
        return has_macro_cue

    @staticmethod
    def sanitize_map_title(raw_title: str, scene: Optional[VisualScene] = None) -> str:
        """Strips leaked prompt scaffolding (e.g. 'TACTICAL MAP OVERLAY DISPLAYING') from map titles."""
        txt = str(raw_title or "").strip()
        txt = re.sub(
            r"^\s*(?:tactical|historical|imperial|archival|animated)?\s*map\s*(?:overlay|plate|graphic|scene|view)?\s*(?:displaying|showing|depicting|illustrating|of|for|:|-)?\s*",
            "",
            txt,
            flags=re.IGNORECASE,
        ).strip()
        if not txt and scene is not None:
            focus = list(getattr(scene, "map_focus", None) or [])
            if focus:
                txt = " — ".join(focus[:2])
            else:
                txt = (getattr(scene, "visual_subject", "") or "").strip()
                txt = re.sub(
                    r"^\s*(?:tactical|historical|imperial|archival)?\s*map\s*(?:overlay|plate|displaying|showing|depicting|of)?\s*",
                    "",
                    txt,
                    flags=re.IGNORECASE,
                ).strip()
        return MapEngine.format_map_label((txt or "HISTORICAL ROUTE").upper(), max_len=30)

    @staticmethod
    def format_map_label(label: str, max_len: int = 24) -> str:
        """Shortens labels strictly on word boundaries so text is never clipped mid-word."""
        clean = " ".join(str(label or "").split()).strip()
        if len(clean) <= max_len:
            return clean
        words = clean.split()
        out: List[str] = []
        total = 0
        for w in words:
            add = len(w) + (1 if out else 0)
            if total + add > max_len:
                break
            out.append(w)
            total += add
        return " ".join(out) if out else clean[:max_len]

    @staticmethod
    def filter_period_labels(
        labels: List[str],
        era_year: Optional[int] = None,
        map_focus: Optional[List[str]] = None,
    ) -> List[str]:
        """Filters out modern highways and anachronistic cities for historical maps."""
        if not labels:
            return []
        focus_low = {str(x).strip().lower() for x in (map_focus or []) if str(x).strip()}
        year = int(era_year) if era_year is not None else None
        # Modern Interstate System began in 1956
        _modern_founding = {
            "las vegas": 1905,
            "phoenix": 1868,
            "los angeles": 1781,
            "anchorage": 1915,
            "miami": 1896,
            "oklahoma city": 1889,
            "tulsa": 1898,
        }
        out: List[str] = []
        for lbl in labels:
            s = str(lbl or "").strip()
            if not s:
                continue
            low = s.lower()
            if year is not None and year < 1956:
                if re.search(r"\b(?:i-\d+|interstate\s+\d+|us-\d+|hwy\s+\d+|route\s+66)\b", low):
                    continue
            if year is not None and low not in focus_low:
                founded = _modern_founding.get(low)
                if founded is not None and year < founded:
                    continue
            out.append(s)
        return out

    @staticmethod
    def validate_map_spec_geography(spec: Dict[str, Any], scene: VisualScene) -> None:
        """
        Fails loudly with scene_id if a map_spec targets a wrong country/continent
        relative to the scene's named locations/map_focus.
        """
        sid = getattr(scene, "scene_id", "???")
        text = " ".join([
            str(getattr(scene, "narration_excerpt", "") or ""),
            str(getattr(scene, "visual_subject", "") or ""),
            " ".join(getattr(scene, "map_focus", None) or []),
            " ".join(getattr(scene, "route_endpoints", None) or []),
        ]).lower()
        us_markers = (
            "utah", "nebraska", "omaha", "california", "sacramento", "san francisco",
            "new york", "sierra nevada", "promontory", "united states", "congress",
            "washington, d.c.", "missouri river", "american river", "cheyenne",
        )
        expects_us = any(m in text for m in us_markers)
        if not expects_us:
            return
        intl_markers = (
            "atlantic", "pacific", "europe", "britain", "british", "england", "london",
            "united kingdom", "france", "germany", "italy", "spain", "russia", "soviet",
            "china", "japan", "mediterranean", "africa", "asia", "constantinople", "turkey",
            "greece", "overseas", "transatlantic", "glob", "world",
        )
        if any(m in text for m in intl_markers):
            return
        # Also allow transatlantic / multi-region geomap routes if at least one layer point touches the US
        if spec.get("engine") == "geomap":
            for layer in (spec.get("layers") or []):
                geom = (layer or {}).get("geom") or {}
                coords = geom.get("coordinates") or []
                pts = [coords] if geom.get("type") == "Point" else coords
                for pt in pts:
                    if isinstance(pt, (list, tuple)) and len(pt) == 2:
                        lon, lat = float(pt[0]), float(pt[1])
                        if -130.0 <= lon <= -60.0 and 20.0 <= lat <= 55.0:
                            # Scene genuinely anchors in the US and pans across an ocean/continent
                            if len(pts) > 1:
                                return
        # Check mapcast highlights
        if spec.get("engine") == "mapcast":
            hl_countries = [
                str(h.get("country", "")).strip().lower()
                for h in (spec.get("highlights") or [])
                if isinstance(h, dict) and h.get("country")
            ]
            wrong = [c for c in hl_countries if c in ("norway", "sweden", "denmark", "germany", "france", "united kingdom", "italy", "spain", "japan", "china", "russia", "australia", "brazil")]
            if wrong:
                raise ValueError(
                    f"Map geography mismatch on scene '{sid}': narration expects United States "
                    f"but map_spec targets wrong country/continent: {wrong}."
                )
        # Check geomap camera center (rough continental bounds for contiguous US)
        if spec.get("engine") == "geomap":
            cam = spec.get("camera") or {}
            for key in ("centerA", "centerB"):
                pt = cam.get(key)
                if isinstance(pt, (list, tuple)) and len(pt) == 2:
                    lon, lat = float(pt[0]), float(pt[1])
                    if not (-130.0 <= lon <= -60.0 and 20.0 <= lat <= 55.0):
                        raise ValueError(
                            f"Map geography mismatch on scene '{sid}': camera.{key}={pt} is outside "
                            "the United States viewport required by the scene narration."
                        )

    @staticmethod
    def normalize_map_spec(spec: Dict[str, Any], scene: VisualScene) -> Dict[str, Any]:
        """
        Enforces project-wide visual quality & geographic accuracy rules on a map_spec:
          - Never label all of Russia as 'SIBERIA'; use 'RUSSIA\\n(Siberia)'.
          - Keep neighboring coastlines visible on offshore scenes (zoom <= 6.2).
          - Ensure consistent paper/oldatlas archival styling (no torn edges, no heavy dots).
          - Keep scene duration synchronized to VisualScene.duration.
        """
        out = dict(spec or {})
        out["duration"] = max(1.5, float(scene.duration or out.get("duration") or 5.0))
        out.setdefault("width", 1280)
        out.setdefault("height", 720)
        out.setdefault("fps", 24)

        if out.get("engine") == "geomap":
            out.setdefault("theme", "oldatlas")
            banner = out.get("banner")
            if isinstance(banner, dict):
                banner = dict(banner)
                banner["title"] = MapEngine.sanitize_map_title(banner.get("title", ""), scene)
                out["banner"] = banner
            raw_cam = out.get("camera")
            cam = dict(raw_cam) if isinstance(raw_cam, dict) else {}
            if cam.get("offshore") and float(cam.get("zoomA", 6.0)) > 6.2:
                cam["zoomA"] = 5.6
                cam["zoomB"] = min(float(cam.get("zoomB", 6.0)), 6.0)
            out["camera"] = cam
        else:
            out["engine"] = "mapcast"
            out.setdefault("basemap", "paper")
            cam_val = out.get("camera")
            if not cam_val or cam_val in ("push-in", "static"):
                hl_cnt = len(out.get("highlights") or []) if isinstance(out.get("highlights"), list) else 1
                out["camera"] = "fly" if hl_cnt >= 2 else "zoom-in"
            if not isinstance(out.get("effects"), dict):
                out["effects"] = {"grade": "muted", "vignette": 0.45, "borders": True}
            raw_hl = out.get("highlights")
            if isinstance(raw_hl, (str, dict)):
                raw_hl = [raw_hl]
            hist_aliases = {
                "rhodesia": "Zimbabwe",
                "southern rhodesia": "Zimbabwe",
                "bechuanaland": "Botswana",
                "zululand": "South Africa",
                "natal": "South Africa",
                "cape colony": "South Africa",
                "transvaal": "South Africa",
                "soviet union": "Russia",
                "ussr": "Russia",
                "formosa": "Taiwan",
                "ceylon": "Sri Lanka",
                "siam": "Thailand",
                "persia": "Iran",
                "tanganyika": "Tanzania",
                "zaire": "Democratic Republic of the Congo",
                "east germany": "Germany",
                "west germany": "Germany",
                "ottoman empire": "Turkey",
                "british empire": "United Kingdom",
                "luzon strait": "Philippines",
                "taiwan strait": "Taiwan",
                "south china sea": "Philippines",
                "southern africa": "South Africa",
                "east asia": "Taiwan",
                "southeast asia": "Philippines",
                "eastern europe": "Poland",
            }
            imperial_palette = ["#B93632", "#6F3B6E", "#C88F36", "#A8894B", "#8B4513"]
            blue_like = {"#1d4ed8", "#2563eb", "#3b82f6", "#1e40af", "#1e3a8a", "#355c8c", "#2f5c85", "#0000ff", "#0284c7", "#0369a1", "#0ea5e9"}
            highlights = []
            for h_idx, h in enumerate(raw_hl or []):
                if isinstance(h, dict):
                    hc = dict(h)
                elif isinstance(h, str) and h.strip():
                    name = h.strip()
                    hc = {"country": name, "label": name.upper(), "color": imperial_palette[h_idx % len(imperial_palette)]}
                else:
                    continue
                if str(hc.get("style", "")).strip().lower() in ("", "solid", "highlight"):
                    hc["style"] = "flag"
                c_col = str(hc.get("color", "") or "").strip().lower()
                if not c_col or c_col in blue_like or c_col == "blue":
                    hc["color"] = imperial_palette[h_idx % len(imperial_palette)]
                c_name = str(hc.get("country", "")).strip()
                mapped = hist_aliases.get(c_name.lower())
                if mapped:
                    hc.setdefault("label", c_name.upper())
                    hc["country"] = mapped
                    c_name = mapped
                lbl = str(hc.get("label", "") or "")
                if c_name.lower() == "russia" and "siberia" in lbl.lower() and "russia" not in lbl.lower():
                    hc["label"] = "RUSSIA\n(Siberia)"
                highlights.append(hc)
            if highlights:
                out["highlights"] = highlights

        return out

    @classmethod
    def infer_map_spec(cls, scene: VisualScene) -> Dict[str, Any]:
        """
        Builds a normalized map_spec from scene.map_spec if present, or infers one
        from the scene's narration_excerpt, visual_subject, and environment.
        """
        if scene.map_spec:
            return cls.normalize_map_spec(scene.map_spec, scene)

        text = f"{scene.visual_subject} {scene.visual_description} {scene.narration_excerpt} {scene.environment}".lower()
        dur = max(1.5, float(scene.duration or 5.0))

        matched_countries: List[Tuple[str, Tuple[float, float]]] = []
        seen_names = set()
        for kw, (cname, ll) in KNOWN_PLACES.items():
            if re.search(rf"\b{re.escape(kw)}\b", text) and cname not in seen_names:
                seen_names.add(cname)
                matched_countries.append((cname, ll))

        is_indoor = bool(_RE_INDOOR_PORTRAIT.search(text) and getattr(scene, "character_ids", None))
        is_pipeline = not is_indoor and bool(_RE_PIPELINE.search(text))
        is_blast = not is_indoor and bool(_RE_BLAST.search(text))
        is_ship = not is_indoor and bool(_RE_SHIP.search(text))
        is_chart = not is_indoor and bool(_RE_CHART.search(text))

        if GEOMAP_ENTRY.exists() and (is_pipeline or is_blast or is_ship or is_chart):
            if not matched_countries:
                raise ValueError(
                    f"Map geography unresolved for geomap scene '{scene.scene_id}': could not resolve "
                    f"any country/region from '{scene.visual_subject}'. Refusing to default to Oslo."
                )
            center = matched_countries[0][1]
            layers: List[Dict[str, Any]] = []
            title = cls.sanitize_map_title(scene.visual_subject or "HISTORICAL MAP", scene)
            year_m = re.search(r"\b(1[789]\d{2}|20[0-2]\d)\b", text)
            tab = year_m.group(1) if year_m else "ARCHIVE"

            if is_blast:
                layers.append({"kind": "point", "geom": {"type": "Point", "coordinates": list(center)}, "start": 0.4, "style": {"marker": "ring", "color": "#8C2D19", "effect": "ripple", "size": 1.3, "label": title}})
                layers.append({"kind": "strike", "geom": {"type": "Point", "coordinates": list(center)}, "start": 1.2, "duration": min(3.8, dur * 0.65), "style": {"size": 1.4, "scorch": True, "flash": True}})
                zoom_a, zoom_b = 5.6, 6.0
            elif is_ship:
                p2 = [center[0] + 2.5, center[1] + 1.2]
                coords = [list(center), p2]
                layers.append({"kind": "line", "geom": {"type": "LineString", "coordinates": coords}, "start": 0.2, "duration": 1.5, "style": {"color": "#2B5B84", "width": 3, "dash": "dashed", "arrow": False}})
                layers.append({"kind": "model3d", "geom": {"type": "LineString", "coordinates": coords}, "start": 0.4, "duration": max(2.0, dur - 0.8), "style": {"source": "builtin:tanker", "color": "#2B5B84", "size": 1.5, "sizeMode": "screen", "motion": "move", "followPath": True}})
                zoom_a, zoom_b = 5.8, 6.2
            elif is_chart:
                layers.append({"kind": "point", "geom": {"type": "Point", "coordinates": list(center)}, "start": 0.4, "style": {"marker": "dot", "color": "#2B5B84", "effect": "pulse", "size": 1.2, "label": title}})
                layers.append({"kind": "chart", "geom": None, "start": 0.7, "duration": 2.0, "hold": max(1.0, dur - 2.8), "style": {"type": "bar", "title": title, "data": "Phase 1: 12\nPhase 2: 48\nPhase 3: 135\nPhase 4: 320", "position": "bottom-right", "accent": "#2B5B84"}})
                zoom_a, zoom_b = 4.8, 5.2
            else:
                p2 = matched_countries[1][1] if len(matched_countries) > 1 else [center[0] - 12.0, center[1] - 4.0]
                coords = [list(center), list(p2)]
                layers.append({"kind": "line", "geom": {"type": "LineString", "coordinates": coords}, "start": 0.5, "duration": max(2.0, dur * 0.7), "style": {"color": "#8C2D19", "width": 5, "dash": "solid", "arrow": True, "glow": True}})
                zoom_a, zoom_b = 4.0, 4.5

            return cls.normalize_map_spec(
                {
                    "engine": "geomap",
                    "theme": "oldatlas",
                    "title": title,
                    "camera": {
                        "centerA": list(center),
                        "centerB": [center[0] + 0.6, center[1] + 0.3],
                        "zoomA": zoom_a,
                        "zoomB": zoom_b,
                        "pitch": 30,
                        "bearing": 0,
                        "offshore": is_blast or is_ship,
                    },
                    "layers": layers,
                    "banner": {"tab": tab, "title": title, "sub": (scene.narration_excerpt or "")[:48]},
                },
                scene,
            )

        if not matched_countries:
            raise ValueError(
                f"Map geography unresolved for scene '{scene.scene_id}': could not resolve any "
                f"country/region from '{scene.visual_subject}'. Refusing to fabricate a fallback map."
            )

        palette = ["#2B5B84", "#8C2D19", "#6E6252", "#B8860B"]
        highlights = []
        for idx, (cname, _) in enumerate(matched_countries[:4]):
            lbl = "RUSSIA\n(Siberia)" if cname == "Russia" and "siberia" in text else cname.upper()
            highlights.append({"country": cname, "style": "flag", "color": palette[idx % len(palette)], "label": lbl})

        camera = "globe" if re.search(r"\b(global|world)\b", text) else ("fly" if len(highlights) >= 2 else "zoom-in")
        return cls.normalize_map_spec(
            {
                "engine": "mapcast",
                "basemap": "paper",
                "camera": camera,
                "effects": {"grade": "muted", "vignette": 0.45, "borders": True},
                "highlights": highlights,
            },
            scene,
        )

    @classmethod
    def direct_map_spec_with_llm(
        cls,
        scene: VisualScene,
        story_context: str = "",
        style_name: str = "Century-Old Photograph",
        engine=None,
        language: str = "en",
        map_style: str = "auto",
        strict_imperial: bool = False,
    ) -> Dict[str, Any]:
        """
        Uses Groq (via `engine`) with a dedicated Map Director prompt tailored to
        `mapcast` and `geomap` so every tactical_map scene has dynamic camera motion,
        clear country/region labels, and animated arrows/pins/highlights.
        Falls back to `infer_map_spec` if `engine` is unavailable or fails.
        """
        if engine is None:
            return cls.infer_map_spec(scene)

        dur = max(1.5, float(scene.duration or 5.0))
        prefer_imperial = bool(strict_imperial) or (map_style or "auto").lower() == "imperial_atlas"
        engine_rule = (
            "2. MANDATORY: ALWAYS output `\"engine\": \"mapcast\"` with `\"basemap\": \"paper\"`. NEVER output `geomap`.\n"
            if prefer_imperial
            else "2. Choose `geomap` whenever the visual describes: arrows/invasions/migrations, rivers/straits/borders, ships/trains/trade routes, explosions/strikes, or a year/event banner.\n"
        )
        system_prompt = (
            "You are a Master Historical & Documentary Map Animation Director.\n"
            "You direct two map rendering engines: `mapcast` and `geomap`. Output ONLY valid JSON.\n\n"
            "STRICT QUALITY RULES:\n"
            "1. NEVER produce a static or unlabeled map. Every scene MUST have active camera motion AND clear visible highlights, arrows, pins, or labels.\n"
            f"{engine_rule}"
            "   `geomap` JSON schema:\n"
            "   {\n"
            '     "engine": "geomap", "theme": "oldatlas",\n'
            '     "camera": {"centerA": [lng1, lat1], "centerB": [lng2, lat2], "zoomA": 4.2, "zoomB": 5.4, "pitch": 32, "bearing": 0},\n'
            '     "banner": {"tab": "YEAR_OR_TAG", "title": "SHORT TITLE", "sub": "Short subtitle"},\n'
            '     "layers": [\n'
            '       {"kind": "line", "anim": "draw", "start": 0.3, "duration": 2.2, "geom": {"type": "LineString", "coordinates": [[lng1, lat1], [lng2, lat2]]}, "style": {"color": "#b91c1c", "width": 5, "dash": "solid", "arrow": true, "glow": true}},\n'
            '       {"kind": "point", "anim": "pop", "start": 0.4, "duration": 0.8, "geom": {"type": "Point", "coordinates": [lng, lat]}, "style": {"marker": "pin", "color": "#b91c1c", "size": 1.3, "effect": "pulse", "label": "PLACE NAME"}},\n'
            '       {"kind": "label", "anim": "typewriter", "start": 0.5, "duration": 1.2, "geom": {"type": "Point", "coordinates": [lng, lat]}, "style": {"text": "REGION NAME", "size": 24, "color": "#fff8eb", "halo": "#2b1d12", "weight": 800, "upper": true}}\n'
            "     ]\n"
            "   }\n"
            "   Note: `centerA` and `centerB` MUST differ slightly and `zoomB > zoomA` so the 3D camera visibly sweeps/zooms!\n\n"
            "3. Choose `mapcast` whenever the visual highlights/compares whole countries, empires, or national data.\n"
            "   `mapcast` JSON schema:\n"
            "   {\n"
            f'     "engine": "mapcast", "basemap": "{"imperial_atlas" if map_style == "imperial_atlas" else "paper"}", "camera": "fly" | "zoom-in" | "globe",\n'
            '     "effects": {"grade": "muted", "vignette": 0.45, "borders": true},\n'
            "     \"highlights\": [{\"country\": \"United Kingdom\", \"label\": \"ENGLAND\", \"style\": \"flag\", \"color\": \"#B93632\", \"capital\": true}]\n"
            "   }\n"
            "   IMPERIAL ATLAS PALETTE RULE (MANDATORY): Blue is STRICTLY reserved for oceans/water — NEVER color any country blue! Use these distinct non-blue faction colors in order:\n"
            "     - Primary focus country: '#B93632' (Imperial Crimson Red)\n"
            "     - Rival/ally 1 (e.g. France): '#6F3B6E' (Royal Plum)\n"
            "     - Rival/ally 2 (e.g. Spain): '#C88F36' (Ochre Gold)\n"
            "     - Empire/ally 3 (e.g. HRE/Germany): '#A8894B' (Warm Sandstone Tan)\n"
            "     - Additional country: '#8B4513' (Burnt Sienna)\n"
            "   CRITICAL for `mapcast`: `country` MUST be a real modern Natural Earth country name (e.g. 'Botswana', 'Zimbabwe', 'South Africa', 'Taiwan', 'Philippines', 'United Kingdom'), NEVER a vague region like 'Southern Africa' or 'Zululand' (put historical/regional names in `label` instead!). NEVER use `camera: \"static\"` or `\"push-in\"`; always use `\"fly\"` (2+ countries), `\"zoom-in\"` (1 country), or `\"globe\"`."
        )
        dir_hint = ""
        if getattr(scene, "director_shot", None) and getattr(scene.director_shot, "map_focus", None):
            dir_hint = f"Director Map Focus: {json.dumps(scene.director_shot.map_focus)}\n"
        user_prompt = (
            f"Scene ID: #{scene.scene_id} (Duration: {dur:.2f}s)\n"
            f"Visual Style: {style_name}\n"
            f"Story Context: {(story_context or '')[:600]}\n"
            f"Spoken Narration: {scene.narration_excerpt}\n"
            f"Target Display Language: {language}\n"
            f"Visual Subject: {scene.visual_subject}\n"
            f"Visual Description: {scene.visual_description}\n"
            f"Environment: {scene.environment}\n"
            f"{dir_hint}\n"
            "Direct the exact JSON spec for this map scene now."
        )
        try:
            raw = engine.generate_text(
                prompt=user_prompt,
                system_prompt=system_prompt,
                temperature=0.2,
                max_tokens=900,
            )
            parsed = engine.repair_and_parse_json(raw)
            if isinstance(parsed, dict) and parsed.get("engine") in ("mapcast", "geomap"):
                enforce_imp = strict_imperial or (getattr(scene, "director_shot", None) is not None and prefer_imperial)
                if enforce_imp and parsed.get("engine") == "geomap":
                    d_countries = []
                    if getattr(scene, "director_shot", None) and getattr(scene.director_shot, "map_focus", None):
                        d_countries = list(scene.director_shot.map_focus.get("countries") or [])
                    if not d_countries:
                        inferred_hl = cls.infer_map_spec(scene).get("highlights") or []
                        d_countries = [h.get("country") for h in inferred_hl if isinstance(h, dict) and h.get("country")] or ["Mongolia"]
                    palette = ["#B93632", "#6F3B6E", "#C88F36", "#A8894B", "#8B4513"]
                    parsed = {
                        "engine": "mapcast",
                        "basemap": "imperial_atlas",
                        "camera": "fly" if len(d_countries) >= 2 else "zoom-in",
                        "effects": {"grade": "muted", "vignette": 0.45, "borders": True},
                        "highlights": [
                            {"country": cn, "label": cn.upper(), "style": "solid", "color": palette[idx % len(palette)], "capital": idx == 0}
                            for idx, cn in enumerate(d_countries[:4])
                        ],
                    }
                elif prefer_imperial and parsed.get("engine") == "mapcast":
                    parsed["basemap"] = "imperial_atlas"
                return cls.normalize_map_spec(parsed, scene)
        except Exception as e:
            print(f"[MapEngine] Groq map direction fallback for scene #{scene.scene_id}: {e}")
        return cls.infer_map_spec(scene)

    @classmethod
    def _prepare_spec(cls, scene: VisualScene, width: int, height: int, fps: int) -> Dict[str, Any]:
        spec = cls.infer_map_spec(scene)
        era_year = getattr(scene, "era_year", None)
        map_focus = list(getattr(scene, "map_focus", None) or [])
        if era_year is not None and isinstance(spec.get("highlights"), list):
            for h in spec["highlights"]:
                if isinstance(h, dict) and h.get("label"):
                    allowed_lbls = cls.filter_period_labels([h["label"]], era_year=era_year, map_focus=map_focus)
                    h["label"] = cls.format_map_label(allowed_lbls[0], max_len=24) if allowed_lbls else ""
        cls.validate_map_spec_geography(spec, scene)
        spec["width"] = width
        spec["height"] = height
        spec["fps"] = fps
        scene.map_spec = spec
        return spec

    @classmethod
    def render_scene_map(
        cls,
        scene: VisualScene,
        maps_dir: Path,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        force: bool = False,
    ) -> Optional[str]:
        """Renders a single tactical_map scene to maps_dir/scene_<scene_id>.mp4 with hash caching."""
        if not cls.is_available():
            raise RuntimeError("MapEngine unavailable: ensure node, ffmpeg, and app/engines/mapcast/node_modules exist.")

        maps_dir.mkdir(parents=True, exist_ok=True)
        out_mp4 = (maps_dir / f"scene_{scene.scene_id}.mp4").resolve()
        hash_file = out_mp4.with_suffix(".mp4.sha256")

        spec = cls._prepare_spec(scene, width, height, fps)
        spec_digest = cls._spec_hash(spec)

        if (
            not force
            and out_mp4.exists()
            and out_mp4.stat().st_size > 0
            and hash_file.exists()
            and hash_file.read_text(encoding="utf-8").strip() == spec_digest
        ):
            scene.map_video_path = str(out_mp4)
            scene.generation_status = "generated"
            return str(out_mp4)

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as tf:
            json.dump(spec, tf, indent=2)
            spec_path = Path(tf.name)

        try:
            proc = subprocess.run(
                ["node", str(RUNNER_SCRIPT), str(spec_path), str(out_mp4)],
                cwd=str(ENGINES_DIR.parent.parent),
                capture_output=True,
                text=True,
                timeout=300,
                **cls._subprocess_kwargs(),
            )
            if proc.returncode != 0 or not out_mp4.exists():
                raise RuntimeError(f"Map render failed for Scene {scene.scene_id}:\n{proc.stderr or proc.stdout}")
            hash_file.write_text(spec_digest, encoding="utf-8")
        finally:
            spec_path.unlink(missing_ok=True)

        scene.map_video_path = str(out_mp4)
        scene.generation_status = "generated"
        return str(out_mp4)

    @classmethod
    def render_all_map_scenes(
        cls,
        scenes: List[VisualScene],
        maps_dir: Path,
        width: int = 1280,
        height: int = 720,
        fps: int = 24,
        force: bool = False,
        progress_callback: Optional[Callable[[int, int, str], None]] = None,
    ) -> int:
        """
        Renders all is_map_scene items using a single batch Playwright manifest
        (reusing one Chromium instance and HTTP server across all scenes).
        """
        map_scenes = [s for s in scenes if s.is_map_scene]
        if not map_scenes:
            return 0
        if not cls.is_available():
            raise RuntimeError("MapEngine unavailable: ensure node, ffmpeg, and app/engines/mapcast/node_modules exist.")

        maps_dir.mkdir(parents=True, exist_ok=True)
        jobs: List[Dict[str, Any]] = []
        pending_scenes: Dict[str, Tuple[VisualScene, Path, str]] = {}
        cached_count = 0

        for sc in map_scenes:
            out_mp4 = (maps_dir / f"scene_{sc.scene_id}.mp4").resolve()
            hash_file = out_mp4.with_suffix(".mp4.sha256")
            spec = cls._prepare_spec(sc, width, height, fps)
            digest = cls._spec_hash(spec)

            if (
                not force
                and out_mp4.exists()
                and out_mp4.stat().st_size > 0
                and hash_file.exists()
                and hash_file.read_text(encoding="utf-8").strip() == digest
            ):
                sc.map_video_path = str(out_mp4)
                sc.generation_status = "generated"
                cached_count += 1
            else:
                jobs.append({"scene_id": sc.scene_id, "spec": spec, "output": str(out_mp4)})
                pending_scenes[sc.scene_id] = (sc, hash_file, digest)

        if not jobs:
            if progress_callback:
                progress_callback(len(map_scenes), len(map_scenes), f"All {cached_count} map animation(s) loaded from cache.")
            return cached_count

        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8") as mf:
            json.dump(jobs, mf, indent=2)
            manifest_path = Path(mf.name)

        done = cached_count
        total = len(map_scenes)
        log_lines: List[str] = []
        try:
            proc = subprocess.Popen(
                ["node", str(RUNNER_SCRIPT), "--manifest", str(manifest_path)],
                cwd=str(ENGINES_DIR.parent.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                **cls._subprocess_kwargs(),
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                line = line.strip()
                if not line:
                    continue
                try:
                    evt = json.loads(line)
                    sid = evt.get("scene_id")
                    if sid in pending_scenes and evt.get("status") == "ok":
                        sc_obj, h_file, digest = pending_scenes[sid]
                        sc_obj.map_video_path = evt["path"]
                        sc_obj.generation_status = "generated"
                        h_file.write_text(digest, encoding="utf-8")
                        done += 1
                        if progress_callback:
                            progress_callback(done, total, f"Rendered map animation {done}/{total} (Scene #{sid})")
                except json.JSONDecodeError:
                    log_lines.append(line)
                    if len(log_lines) > 25:
                        log_lines.pop(0)
            ret = proc.wait(timeout=max(300, len(jobs) * 180))
            if ret != 0:
                tail = " | ".join(log_lines[-6:])
                raise RuntimeError(f"Batch map render exited with code {ret}" + (f": {tail}" if tail else ""))
        finally:
            manifest_path.unlink(missing_ok=True)

        return done
