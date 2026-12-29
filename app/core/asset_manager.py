"""
Image Asset Manager for scanning, auto-matching, and binding generated images to scenes.
"""
import json
import re
from pathlib import Path
from typing import Any, List, Dict, Optional, Tuple
from PIL import Image
from app.models.scene import VisualScene


IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
MANIFEST_FILENAME = "download_manifest.json"


def natural_sort_key(p: Path) -> list:
    """Sort filenames naturally (e.g. 1, 2, 10 instead of 1, 10, 2)."""
    return [int(text) if text.isdigit() else text.lower() for text in re.split(r"(\d+)", p.name)]


def extract_scene_number_from_filename(filename: str) -> int:
    """
    Extracts the authoritatively intended scene index from an image filename.
    Handles:
      - Pure numeric: '001.png', '1.png', '137.png'
      - Leading prompt prefix: '01 Wide nighttime rooftop 51 floor.png' -> 1
      - Standard prefixes: 'scene_001.png', 'shot-04.jpg', 'img_12.webp' -> 1, 4, 12
      - Batch timestamp files: 'generated_images_1794742657231_001.png' -> 1
      - Trailing numbers: 'walter_rooftop_14.png' -> 14
    """
    stem = re.sub(r"\.[a-zA-Z0-9]+$", "", filename).strip()

    # 1. Pure numeric: "001", "1", "137"
    if stem.isdigit():
        return int(stem)

    # 2. Leading number prefix e.g. "01 Wide...", "01_Wide...", "001-scene..."
    m_lead = re.match(r"^(\d{1,4})[\s_\-\.]", stem)
    if m_lead:
        return int(m_lead.group(1))

    # 3. Standard scene/shot/image prefix: "scene_001", "shot-02", "img_003"
    m_prefix = re.search(r"(?:scene|shot|image|img|frame)[\s_\-]*0*(\d{1,4})", stem, re.IGNORECASE)
    if m_prefix:
        return int(m_prefix.group(1))

    # 4. Trailing number e.g. "generated_images_1794742657231_001", "walter_rooftop_014"
    m_trail = re.search(r"[\s_\-]0*(\d{1,4})$", stem)
    if m_trail:
        return int(m_trail.group(1))

    # 5. Fallback: all numbers filtering out timestamps (<= 4 digits)
    all_nums = re.findall(r"\b\d{1,4}\b", stem)
    if all_nums:
        return int(all_nums[0])

    return -1


class AssetManager:
    """Discovers generated images, auto-extracts zip batches using a deterministic manifest, and binds them to scenes."""

    @classmethod
    def write_download_manifest(cls, target_dir: Path, entries: List[Dict[str, Any]]) -> Path:
        """
        Records each account's assigned 1-based prompt range [start, end] BEFORE download.
        Validates that ranges do not overlap or duplicate.
        """
        target_dir = Path(target_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        seen_ranges: List[Tuple[int, int, str]] = []
        normalized: List[Dict[str, Any]] = []
        for entry in entries:
            acc = str(entry.get("account") or "").strip()
            start = int(entry["start"])
            end = int(entry["end"])
            if start < 1 or end < start:
                raise ValueError(f"Invalid manifest range for {acc or 'account'}: [{start}, {end}]")
            for s0, e0, a0 in seen_ranges:
                if not (end < s0 or start > e0):
                    raise ValueError(
                        f"Overlapping manifest prompt ranges: {acc} [{start}-{end}] overlaps {a0} [{s0}-{e0}]"
                    )
            seen_ranges.append((start, end, acc))
            normalized.append({
                "account": acc,
                "start": start,
                "end": end,
                "count": end - start + 1,
                "download_dir": str(entry.get("download_dir") or (target_dir / acc)),
            })
        normalized.sort(key=lambda e: e["start"])
        manifest_path = target_dir / MANIFEST_FILENAME
        manifest_path.write_text(json.dumps({"version": 1, "batches": normalized}, indent=2), encoding="utf-8")
        return manifest_path

    @classmethod
    def load_download_manifest(cls, target_dir: Path) -> Optional[List[Dict[str, Any]]]:
        """Loads download_manifest.json from target_dir (or its parent) if present."""
        target_dir = Path(target_dir)
        for cand in (target_dir / MANIFEST_FILENAME, target_dir.parent / MANIFEST_FILENAME):
            if cand.is_file():
                data = json.loads(cand.read_text(encoding="utf-8"))
                batches = data.get("batches") if isinstance(data, dict) else data
                if isinstance(batches, list) and batches:
                    return batches
        return None

    @classmethod
    def bind_by_manifest(
        cls,
        scenes: List[VisualScene],
        images_folder: str,
        manifest: Optional[List[Dict[str, Any]]] = None,
        maps_folder: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Deterministically binds multi-account downloads strictly by manifest prompt range.
        - Never relies on arrival order, zip mtime, or filename order across accounts.
        - Duplicate global prompt numbers raise ValueError visibly (never silently overwrite).
        - Missing prompt numbers are reported against their exact scene_id (never filled
          by the next sequential image).
        """
        img_root = Path(images_folder)
        batches = manifest if manifest is not None else cls.load_download_manifest(img_root)
        if not batches:
            raise ValueError(f"No download manifest found in '{img_root}'.")

        still_scenes = [s for s in scenes if getattr(s, "needs_still_image_export", True)]
        prompt_to_scene: Dict[int, VisualScene] = {idx + 1: s for idx, s in enumerate(still_scenes)}

        max_manifest_end = max(int(b["end"]) for b in batches)
        non_empty_acc_dirs = 0
        for b in batches:
            b_cand = Path(b.get("download_dir") or (img_root / str(b.get("account") or "")))
            if not b_cand.exists() and (img_root / str(b.get("account") or "")).exists():
                b_cand = img_root / str(b.get("account") or "")
            if b_cand.exists() and any(
                f.is_file() and (f.suffix.lower() in IMAGE_EXTENSIONS or f.suffix.lower() == ".zip")
                for f in b_cand.iterdir()
            ):
                non_empty_acc_dirs += 1
        single_folder_bulk = (non_empty_acc_dirs <= 1)

        global_files: Dict[int, Path] = {}
        duplicates: List[Tuple[int, str, str]] = []

        import zipfile, tempfile, shutil
        for batch in batches:
            acc = str(batch.get("account") or "").strip()
            start = int(batch["start"])
            end = int(batch["end"])
            b_dir = Path(batch.get("download_dir") or (img_root / acc))
            if not b_dir.exists() and (img_root / acc).exists():
                b_dir = img_root / acc
            if not b_dir.exists():
                continue

            # Extract any zips inside this account's own directory first
            for zp in sorted(b_dir.glob("*.zip")):
                if zp.name.endswith(".zip.extracted"):
                    continue
                with tempfile.TemporaryDirectory() as td:
                    with zipfile.ZipFile(zp, "r") as zf:
                        zf.extractall(td)
                    for extracted in sorted(Path(td).rglob("*"), key=natural_sort_key):
                        if extracted.is_file() and extracted.suffix.lower() in IMAGE_EXTENSIONS:
                            dest = b_dir / extracted.name
                            if dest.exists():
                                dup_n = extract_scene_number_from_filename(extracted.name)
                                raise ValueError(
                                    f"Duplicate image '{extracted.name}' (prompt #{dup_n}) in {acc} batch [{start}-{end}]."
                                )
                            shutil.copy2(extracted, dest)
                archive_dir = b_dir / ".extracted_zips"
                archive_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(zp), str(archive_dir / zp.name))

            acc_files = [
                f for f in sorted(b_dir.iterdir(), key=natural_sort_key)
                if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS
                and not f.name.lower().startswith(("000_thumb", "thumb", "cover"))
                and "thumbnail" not in f.name.lower()
            ]
            for f in acc_files:
                raw_num = extract_scene_number_from_filename(f.name)
                if raw_num <= 0:
                    raise ValueError(
                        f"Cannot determine prompt number for '{f.name}' in {acc} batch [{start}-{end}]."
                    )
                if start <= raw_num <= end:
                    global_num = raw_num
                elif 1 <= raw_num <= (end - start + 1):
                    global_num = start + raw_num - 1
                elif single_folder_bulk and 1 <= raw_num <= max_manifest_end:
                    global_num = raw_num
                else:
                    raise ValueError(
                        f"Image '{f.name}' (#{raw_num}) in {acc} falls outside manifest range [{start}-{end}]."
                    )

                if global_num in global_files:
                    duplicates.append((global_num, str(global_files[global_num]), str(f)))
                else:
                    global_files[global_num] = f

        if duplicates:
            details = "; ".join(f"#{n}: '{p1}' vs '{p2}'" for n, p1, p2 in duplicates)
            raise ValueError(f"Duplicate prompt numbers detected in manifest binding: {details}")

        maps_dir = Path(maps_folder) if maps_folder else (img_root.parent / "maps")
        stickadox_dir = maps_dir.parent / "stickadox"
        motion_dir = maps_dir.parent / "motion"
        updated_scenes: List[VisualScene] = []
        bound_count = 0
        missing_scene_ids: List[str] = []
        missing_prompt_numbers: List[int] = []

        still_idx = 0
        for sc in scenes:
            sc_copy = sc.model_copy(deep=True)
            if sc_copy.is_stickadox_scene:
                if not (sc_copy.stickadox_video_path and Path(sc_copy.stickadox_video_path).exists()):
                    if stickadox_dir.exists():
                        for cand in (stickadox_dir / f"stickadox_{sc_copy.scene_id}.mp4", stickadox_dir / f"{sc_copy.scene_id}.mp4"):
                            if cand.exists():
                                sc_copy.stickadox_video_path = str(cand.resolve())
                                break
                if sc_copy.stickadox_video_path and Path(sc_copy.stickadox_video_path).exists():
                    bound_count += 1
                updated_scenes.append(sc_copy)
                continue
            if sc_copy.is_map_scene:
                if not (sc_copy.map_video_path and Path(sc_copy.map_video_path).exists()):
                    if maps_dir.exists():
                        for cand in (maps_dir / f"scene_{sc_copy.scene_id}.mp4", maps_dir / f"{sc_copy.scene_id}.mp4"):
                            if cand.exists():
                                sc_copy.map_video_path = str(cand.resolve())
                                break
                if sc_copy.map_video_path and Path(sc_copy.map_video_path).exists():
                    bound_count += 1
                updated_scenes.append(sc_copy)
                continue
            if sc_copy.is_motion_scene:
                if not (sc_copy.motion_video_path and Path(sc_copy.motion_video_path).exists()):
                    if motion_dir.exists():
                        for cand in (motion_dir / f"motion_{sc_copy.scene_id}.mp4", motion_dir / f"{sc_copy.scene_id}.mp4"):
                            if cand.exists():
                                sc_copy.motion_video_path = str(cand.resolve())
                                break
                if sc_copy.motion_video_path and Path(sc_copy.motion_video_path).exists():
                    bound_count += 1
                updated_scenes.append(sc_copy)
                continue

            still_idx += 1
            if still_idx in global_files:
                sc_copy.image_path = str(global_files[still_idx].resolve())
                bound_count += 1
            else:
                sc_copy.image_path = None
                missing_scene_ids.append(sc_copy.scene_id)
                missing_prompt_numbers.append(still_idx)
            updated_scenes.append(sc_copy)

        return {
            "scenes": updated_scenes,
            "bound_count": bound_count,
            "missing_scene_ids": missing_scene_ids,
            "missing_prompt_numbers": missing_prompt_numbers,
            "duplicate_numbers": duplicates,
        }

    @classmethod
    def get_highest_scene_number_in_folder(cls, target_dir: Path) -> int:
        """
        Scans target_dir for existing image files and returns the highest scene number found.
        Returns 0 if no valid numbered images exist.
        """
        if not target_dir.exists() or not target_dir.is_dir():
            return 0
        if cls.load_download_manifest(target_dir) is not None:
            # Never flatten account subfolders when a manifest governs prompt ranges.
            return 0

        highest = 0
        for f in target_dir.iterdir():
            if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS:
                fname_lower = f.name.lower()
                if fname_lower.startswith(("000_thumb", "thumb", "cover")) or "thumbnail" in fname_lower:
                    continue
                num = extract_scene_number_from_filename(f.name)
                if num > highest:
                    highest = num
        return highest

    @classmethod
    def consolidate_and_flatten_subfolders(cls, target_dir: Path) -> int:
        """
        Scans target_dir for any accidental subfolders (e.g. acc1, acc2, acc3, batch1, etc.).
        If subfolders contain images or zips:
          - Moves any zips directly into target_dir
          - Renames any loose subfolder images sequentially (continuing from target_dir's current highest)
          - Moves them directly out into target_dir
          - Moves any archive zips to target_dir/.extracted_zips
          - Deletes the empty subfolders so target_dir remains a clean, single-level flat directory.
        Returns total number of images flattened into target_dir.
        """
        import shutil
        if not target_dir.exists() or not target_dir.is_dir():
            return 0
        if cls.load_download_manifest(target_dir) is not None:
            # Never flatten account subfolders when a manifest governs prompt ranges.
            return 0

        subdirs = [
            d for d in target_dir.iterdir()
            if d.is_dir() and not d.name.startswith(".") and d.name != ".extracted_zips" and d.name != ".thumbnails"
        ]
        if not subdirs:
            return 0

        subdirs.sort(key=natural_sort_key)
        total_flattened = 0
        archive_dir = target_dir / ".extracted_zips"
        archive_dir.mkdir(parents=True, exist_ok=True)

        for sdir in subdirs:
            # 1. Check for any zips inside sdir and move them to target_dir for extraction
            for z in list(sdir.glob("*.zip")):
                dest_zip = target_dir / z.name
                if dest_zip.exists():
                    dest_zip = target_dir / f"{sdir.name}_{z.name}"
                shutil.move(str(z), str(dest_zip))

            # Move any inner .extracted_zips to target_dir/.extracted_zips
            inner_ext = sdir / ".extracted_zips"
            if inner_ext.exists():
                for z in inner_ext.glob("*.zip"):
                    dest_z = archive_dir / z.name
                    if not dest_z.exists():
                        shutil.move(str(z), str(dest_z))
                shutil.rmtree(str(inner_ext), ignore_errors=True)

            # 2. Find all loose images in sdir
            sub_images = [f for f in sdir.iterdir() if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS]
            if sub_images:
                sub_images.sort(key=natural_sort_key)
                current_highest = cls.get_highest_scene_number_in_folder(target_dir)

                # Check if already uniquely sequenced above current_highest
                inner_nums = [extract_scene_number_from_filename(f.name) for f in sub_images]
                valid_inner = [n for n in inner_nums if n > 0]
                already_sequenced = (len(valid_inner) == len(sub_images) and min(valid_inner) > current_highest)

                for idx, img_f in enumerate(sub_images):
                    fname_lower = img_f.name.lower()
                    if fname_lower.startswith(("000_thumb", "thumb", "cover")) or "thumbnail" in fname_lower:
                        dest_path = target_dir / f"000_thumbnail{img_f.suffix.lower()}"
                        shutil.move(str(img_f), str(dest_path))
                        total_flattened += 1
                        continue

                    if already_sequenced:
                        target_seq_num = valid_inner[idx]
                    else:
                        target_seq_num = current_highest + idx + 1

                    dest_path = target_dir / f"{target_seq_num:03d}{img_f.suffix.lower()}"
                    while dest_path.exists():
                        target_seq_num += 1
                        dest_path = target_dir / f"{target_seq_num:03d}{img_f.suffix.lower()}"

                    shutil.move(str(img_f), str(dest_path))
                    total_flattened += 1

            # 3. Clean up the empty subfolder
            try:
                shutil.rmtree(str(sdir), ignore_errors=True)
            except Exception:
                pass

        return total_flattened

    @classmethod
    def extract_and_sequentially_rename_zips(cls, target_dir: Path) -> int:
        """
        Extracts all .zip files in target_dir (and subdirs) using a temporary folder,
        and sequentially numbers them:
          - First zip batch: 001..100
          - Second zip batch: 101..200
          - Third zip batch: 201..300, etc.
        Based on the current highest image number already present in target_dir.
        Returns total number of newly extracted images.
        """
        import zipfile
        import shutil
        import tempfile

        if not target_dir.exists():
            return 0

        total_extracted = cls.consolidate_and_flatten_subfolders(target_dir)

        # Collect all candidate zip files in target_dir (and subdirectories like acc1, acc2)
        zip_files: List[Path] = []
        for p in list(target_dir.glob("*.zip")):
            if not p.name.endswith(".zip.extracted"):
                zip_files.append(p)

        for sdir in [d for d in target_dir.iterdir() if d.is_dir() and not d.name.startswith(".") and d.name != ".extracted_zips"]:
            for p in list(sdir.glob("*.zip")):
                if not p.name.endswith(".zip.extracted"):
                    zip_files.append(p)

        if not zip_files:
            return 0

        # Sort zip files deterministically (natural name sort, then mtime)
        zip_files.sort(key=lambda z: (natural_sort_key(z), z.stat().st_mtime))

        total_extracted = 0
        archive_dir = target_dir / ".extracted_zips"
        archive_dir.mkdir(parents=True, exist_ok=True)

        for zip_p in zip_files:
            try:
                # Find current highest image number in target_dir before extracting this zip
                current_highest = cls.get_highest_scene_number_in_folder(target_dir)

                with tempfile.TemporaryDirectory() as temp_dir_str:
                    temp_dir = Path(temp_dir_str)

                    # 1. Extract zip into temp folder
                    with zipfile.ZipFile(zip_p, "r") as zf:
                        zf.extractall(temp_dir)

                    # 2. Find all images inside temp_dir
                    raw_extracted: List[Path] = []
                    for f in temp_dir.rglob("*"):
                        if f.is_file() and f.suffix.lower() in IMAGE_EXTENSIONS:
                            raw_extracted.append(f)

                    if not raw_extracted:
                        continue

                    # 3. Sort extracted images naturally
                    raw_extracted.sort(key=natural_sort_key)

                    # 4. Check if extracted images already have higher sequence numbers
                    inner_nums = [extract_scene_number_from_filename(f.name) for f in raw_extracted]
                    valid_inner_nums = [n for n in inner_nums if n > 0]

                    already_sequenced = (
                        len(valid_inner_nums) == len(raw_extracted) and
                        min(valid_inner_nums) > current_highest
                    )

                    start_idx = current_highest

                    for idx, img_file in enumerate(raw_extracted):
                        # Handle thumbnail images specially
                        fname_lower = img_file.name.lower()
                        if fname_lower.startswith(("000_thumb", "thumb", "cover")) or "thumbnail" in fname_lower:
                            dest_name = f"000_thumbnail{img_file.suffix.lower()}"
                            dest_path = target_dir / dest_name
                            shutil.copy2(img_file, dest_path)
                            total_extracted += 1
                            continue

                        if already_sequenced:
                            target_seq_num = valid_inner_nums[idx]
                        else:
                            # Sequentially rename:
                            # If current_highest is 0 -> 001, 002, ... 100
                            # If current_highest is 100 -> 101, 102, ... 137
                            target_seq_num = start_idx + idx + 1

                        dest_name = f"{target_seq_num:03d}{img_file.suffix.lower()}"
                        dest_path = target_dir / dest_name
                        shutil.copy2(img_file, dest_path)
                        total_extracted += 1

                # Move processed zip to archive folder or mark it
                try:
                    dest_archive_zip = archive_dir / zip_p.name
                    if dest_archive_zip.exists():
                        dest_archive_zip.unlink()
                    shutil.move(str(zip_p), str(dest_archive_zip))
                except Exception:
                    marker = zip_p.with_suffix(".zip.extracted")
                    if marker.exists():
                        marker.unlink()
                    zip_p.rename(marker)

                print(f"[AssetManager] Sequentially extracted {len(raw_extracted)} images from {zip_p.name} -> scenes starting at {start_idx + 1}")

            except Exception as e:
                print(f"[AssetManager] Error processing zip {zip_p.name}: {e}")

        total_extracted += cls.consolidate_and_flatten_subfolders(target_dir)
        return total_extracted

    @classmethod
    def scan_folder_for_images(cls, folder_path: str) -> List[Path]:
        path = Path(folder_path)
        if not path.exists() or not path.is_dir():
            return []

        # Automatically flatten any accidental subfolders into the main directory
        cls.consolidate_and_flatten_subfolders(path)

        images = []
        for file in sorted(path.iterdir(), key=natural_sort_key):
            if file.is_file() and file.suffix.lower() in IMAGE_EXTENSIONS:
                fname_lower = file.name.lower()
                if fname_lower.startswith(("000_thumb", "thumb", "cover")) or "thumbnail" in fname_lower:
                    continue
                images.append(file)
        return images

    @classmethod
    def auto_bind_images_to_scenes(
        cls,
        scenes: List[VisualScene],
        images_folder: str,
        has_batch_thumbnail: Optional[bool] = False,
        maps_folder: Optional[str] = None
    ) -> Tuple[List[VisualScene], int]:
        """
        Matches images in images_folder to non-map scenes and binds rendered map MP4s
        to tactical_map scenes in their exact narration durations.
        When map scenes are excluded from copied prompts, sequential zip images (001..N)
        are mapped 1-to-1 onto the N non-map scenes in order.
        Returns (updated_scenes, bound_count).
        """
        if not scenes:
            return scenes, 0

        manifest = cls.load_download_manifest(Path(images_folder)) if images_folder else None
        if manifest is not None:
            res = cls.bind_by_manifest(scenes, images_folder, manifest=manifest, maps_folder=maps_folder)
            bound_stills = sum(
                1 for s in res["scenes"]
                if getattr(s, "needs_image_prompt", True) and s.image_path and Path(s.image_path).is_file()
            )
            if bound_stills > 0:
                if res["missing_scene_ids"]:
                    print(
                        f"[AssetManager] WARNING: {len(res['missing_scene_ids'])} scene(s) missing images "
                        f"(not filled sequentially): {', '.join(res['missing_scene_ids'][:20])}"
                    )
                return res["scenes"], res["bound_count"]
            print("[AssetManager] Manifest matched 0 still images — falling back to images/ folder scan.")

        image_files = cls.scan_folder_for_images(images_folder) if images_folder else []
        maps_dir = Path(maps_folder) if maps_folder else (Path(images_folder).parent / "maps" if images_folder else None)

        # Pass 1: Categorize into direct numbered files vs batch continuation files
        clean_map: Dict[int, Path] = {}
        batch_continuation: List[Path] = []

        for img in image_files:
            if img.name.lower().startswith("generated_images_"):
                batch_continuation.append(img)
            else:
                num_val = extract_scene_number_from_filename(img.name)
                if num_val > 0:
                    clean_map[num_val] = img

        # Pass 2: Offset continuation batch files
        number_map: Dict[int, Path] = dict(clean_map)
        if batch_continuation:
            max_clean = max(clean_map.keys()) if clean_map else 0
            for b_img in batch_continuation:
                sub_num = extract_scene_number_from_filename(b_img.name)
                if sub_num > 0:
                    target_num = (max_clean + sub_num) if sub_num in clean_map else sub_num
                    number_map[target_num] = b_img

        ordered_images = [number_map[k] for k in sorted(number_map.keys())] if len(number_map) == len(image_files) and image_files else image_files
        non_map_indices = [i for i, sc in enumerate(scenes) if sc.needs_image_prompt]
        has_map_scenes = len(non_map_indices) < len(scenes)
        explicit_scene_ids = {f"scene_{sc.scene_id.lower()}" for sc in scenes}
        has_explicit_scene_names = bool(image_files) and any(img.stem.lower() in explicit_scene_ids for img in image_files)
        sequential_non_map_mode = has_map_scenes and bool(ordered_images) and not has_explicit_scene_names

        bound_count = 0
        updated_scenes = []
        non_map_cursor = 0
        stickadox_dir = (maps_dir.parent / "stickadox") if maps_dir else None
        motion_dir = (maps_dir.parent / "motion") if maps_dir else None
        overlays_dir = (maps_dir.parent / "overlays") if maps_dir else None

        for i, sc in enumerate(scenes):
            sc_copy = sc.model_copy(deep=True)

            # Stickadox animation scene: bind rendered Stickadox .mp4 and never consume a still image
            if sc_copy.is_stickadox_scene:
                resolved_stk: Optional[Path] = None
                if sc_copy.stickadox_video_path and Path(sc_copy.stickadox_video_path).exists():
                    resolved_stk = Path(sc_copy.stickadox_video_path)
                elif stickadox_dir and stickadox_dir.exists():
                    for cand in (stickadox_dir / f"stickadox_{sc_copy.scene_id}.mp4", stickadox_dir / f"{sc_copy.scene_id}.mp4"):
                        if cand.exists():
                            resolved_stk = cand
                            break
                if resolved_stk:
                    sc_copy.stickadox_video_path = str(resolved_stk.resolve())
                    bound_count += 1
                updated_scenes.append(sc_copy)
                continue

            # Map animation scene: bind rendered map .mp4 and never consume a still image
            if sc_copy.is_map_scene:
                resolved_mp4: Optional[Path] = None
                if sc_copy.map_video_path and Path(sc_copy.map_video_path).exists():
                    resolved_mp4 = Path(sc_copy.map_video_path)
                elif maps_dir and maps_dir.exists():
                    for cand in (maps_dir / f"scene_{sc_copy.scene_id}.mp4", maps_dir / f"{sc_copy.scene_id}.mp4"):
                        if cand.exists():
                            resolved_mp4 = cand
                            break
                if resolved_mp4:
                    sc_copy.map_video_path = str(resolved_mp4.resolve())
                    bound_count += 1
                updated_scenes.append(sc_copy)
                continue

            # Motion graphic scene: bind rendered motion .mp4 if present
            if sc_copy.is_motion_scene:
                resolved_mot: Optional[Path] = None
                if sc_copy.motion_video_path and Path(sc_copy.motion_video_path).exists():
                    resolved_mot = Path(sc_copy.motion_video_path)
                elif motion_dir and motion_dir.exists():
                    for cand in (motion_dir / f"motion_{sc_copy.scene_id}.mp4", motion_dir / f"{sc_copy.scene_id}.mp4"):
                        if cand.exists():
                            resolved_mot = cand
                            break
                if resolved_mot:
                    sc_copy.motion_video_path = str(resolved_mot.resolve())
                    bound_count += 1
                    updated_scenes.append(sc_copy)
                    continue

            # Optional transparent overlay video binding (does not skip base image)
            if not (sc_copy.overlay_video_path and Path(sc_copy.overlay_video_path).exists()):
                if overlays_dir and overlays_dir.exists():
                    for cand in (overlays_dir / f"overlay_{sc_copy.scene_id}.webm", overlays_dir / f"overlay_{sc_copy.scene_id}.mov"):
                        if cand.exists():
                            sc_copy.overlay_video_path = str(cand.resolve())
                            break

            # Non-map still-image scene
            if sequential_non_map_mode:
                if non_map_cursor < len(ordered_images):
                    sc_copy.image_path = str(ordered_images[non_map_cursor].resolve())
                    bound_count += 1
                    non_map_cursor += 1
            else:
                scene_num = i + 1
                try:
                    scene_id_num = int(re.findall(r"\d+", sc.scene_id)[-1])
                except (IndexError, ValueError):
                    scene_id_num = scene_num

                if scene_id_num in number_map:
                    sc_copy.image_path = str(number_map[scene_id_num].resolve())
                    bound_count += 1
                elif non_map_cursor < len(ordered_images):
                    sc_copy.image_path = str(ordered_images[non_map_cursor].resolve())
                    bound_count += 1
                    non_map_cursor += 1

            updated_scenes.append(sc_copy)

        return updated_scenes, bound_count

    @classmethod
    def generate_thumbnail(
        cls,
        image_path: str,
        thumb_size: Tuple[int, int] = (160, 90)
    ) -> Optional[str]:
        """Generates and caches a lightweight thumbnail file for UI previews."""
        img_p = Path(image_path)
        if not img_p.exists():
            return None

        thumb_dir = img_p.parent / ".thumbnails"
        thumb_dir.mkdir(parents=True, exist_ok=True)
        thumb_path = thumb_dir / f"thumb_{img_p.stem}.jpg"

        if thumb_path.exists() and thumb_path.stat().st_mtime >= img_p.stat().st_mtime:
            return str(thumb_path.resolve())

        try:
            with Image.open(img_p) as img:
                img = img.convert("RGB")
                img.thumbnail(thumb_size, Image.Resampling.LANCZOS)
                img.save(thumb_path, "JPEG", quality=85)
            return str(thumb_path.resolve())
        except Exception:
            return None
