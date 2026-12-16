"""
Interactive Modal Cloud Runner for VoxForge Studio (joybenny444).
1. Takes a folder with audio + speech.json + script.txt
2. Runs Stage 1-3 + up to 30 parallel CPU map/motion/Stickadox workers on Modal (with live progress + timestamps)
3. Saves & prints the download link for image_prompts_only.txt
4. Waits for you to provide the images .zip (or folder with .zip/images)
5. Uploads images, renders final_video.mp4 across 4 parallel Modal L4 GPUs (h264_nvenc), and downloads with live progress
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
import warnings
import zipfile
from datetime import datetime
from pathlib import Path

warnings.filterwarnings("ignore", category=DeprecationWarning, module=r"modal.*")
os.environ["MODAL_PROFILE"] = "joybenny444"

import modal

_START_TS = time.monotonic()


def log(msg: str) -> None:
    now = datetime.now().strftime("%H:%M:%S")
    elapsed = int(time.monotonic() - _START_TS)
    mm, ss = divmod(elapsed, 60)
    print(f"[{now} | +{mm:02d}:{ss:02d}] {msg}", flush=True)


HISTORY_PATH = Path(__file__).resolve().parent.parent / "projects" / "modal_history.json"


def _save_history(folder: Path, project_id: str, prompts_url: str = "", video_url: str = "") -> None:
    try:
        HISTORY_PATH.parent.mkdir(parents=True, exist_ok=True)
        hist = json.loads(HISTORY_PATH.read_text(encoding="utf-8")) if HISTORY_PATH.exists() else {}
        key = str(folder.resolve())
        entry = hist.get(key, {})
        entry["project_id"] = project_id
        entry["updated_at"] = datetime.now().isoformat(timespec="seconds")
        if prompts_url:
            entry["prompts_url"] = prompts_url
        if video_url:
            entry["video_url"] = video_url
        hist[key] = entry
        hist["_latest"] = entry
        HISTORY_PATH.write_text(json.dumps(hist, indent=2), encoding="utf-8")
    except Exception:
        pass


def _resolve_project_id(raw_pid: str, folder: Path) -> str:
    if raw_pid.upper() != "AUTO":
        return raw_pid
    if HISTORY_PATH.exists():
        hist = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        rec = hist.get(str(folder.resolve())) or hist.get("_latest")
        if isinstance(rec, dict) and rec.get("project_id"):
            return str(rec["project_id"])
    raise ValueError("No saved Project ID found in modal_history.json for AUTO resolution.")


def _clean_path(raw: str) -> Path:
    return Path(raw.strip().strip('"').strip("'"))


def _find_input_files(folder: Path):
    audio = None
    for name in ("speech.mp3", "speech.wav", "audio.mp3", "audio.wav"):
        if (folder / name).is_file():
            audio = folder / name
            break
    if audio is None:
        cands = sorted(list(folder.glob("*.mp3")) + list(folder.glob("*.wav")))
        audio = cands[0] if cands else None

    speech_json = folder / "speech.json"
    if not speech_json.is_file():
        jsons = sorted(folder.glob("*.json"))
        speech_json = jsons[0] if jsons else None

    script_txt = folder / "script.txt"
    if not script_txt.is_file():
        txts = [p for p in sorted(folder.glob("*.txt")) if "prompt" not in p.name.lower()]
        script_txt = txts[0] if txts else None

    return audio, speech_json, script_txt


def _resolve_images_zip(target: Path) -> tuple[Path, bool]:
    """Returns (zip_path, is_temp_zip)."""
    if target.is_file() and target.suffix.lower() == ".zip":
        return target, False
    if target.is_dir():
        zips = sorted(target.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True)
        if zips:
            return zips[0], False
        imgs = sorted(
            [p for p in target.rglob("*") if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")],
            key=lambda p: p.name,
        )
        if imgs:
            tmp_zip = Path(tempfile.gettempdir()) / f"voxforge_imgs_{os.getpid()}.zip"
            with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                for img in imgs:
                    zf.write(img, arcname=img.name)
            return tmp_zip, True
    raise FileNotFoundError(f"No .zip or image files found at: {target}")


def _wait_with_live_progress(call, project_id: str, status_dict) -> dict:
    last_msg = ""
    while True:
        try:
            st = status_dict.get(project_id)
            if isinstance(st, dict):
                msg = f"[{st.get('phase', 'work').upper()}] {st.get('message', '')}"
                if msg != last_msg:
                    log(msg)
                    last_msg = msg
        except Exception:
            pass
        try:
            return call.get(timeout=3)
        except TimeoutError:
            continue


def _download_with_progress(vol, remote_path: str, out_local: Path, expected_mb: float) -> None:
    t0 = time.monotonic()
    downloaded = 0
    last_print = 0.0
    total_bytes = max(1, int(expected_mb * 1024 * 1024))
    with open(out_local, "wb") as f:
        for chunk in vol.read_file(remote_path):
            f.write(chunk)
            downloaded += len(chunk)
            now = time.monotonic()
            if now - last_print >= 2.0:
                mb_done = downloaded / (1024 * 1024)
                pct = min(99.9, (downloaded / total_bytes) * 100.0)
                speed = mb_done / max(0.1, now - t0)
                log(f"[DOWNLOAD] {mb_done:.1f} / {expected_mb:.1f} MB ({pct:.1f}%) — {speed:.2f} MB/s")
                last_print = now
    mb_final = downloaded / (1024 * 1024)
    log(f"[DOWNLOAD] Complete: {mb_final:.2f} MB saved to {out_local}")


def main():
    import argparse

    parser = argparse.ArgumentParser(description="VoxForge Studio - Modal Cloud Runner")
    parser.add_argument("folder", nargs="?", help="Folder containing audio, speech.json, script.txt")
    parser.add_argument("--ratio", type=float, default=None, help="Animation ratio (e.g. 0.5 for 50/50)")
    parser.add_argument("--style", default=None, help="Visual style ID (e.g. century_old_photograph)")
    parser.add_argument("--lang", default=None, help="Language code (e.g. en, de)")
    parser.add_argument("--narrator", default=None, help="Narrator overlay preset (none or scholar_historian)")
    parser.add_argument("--prepare-only", action="store_true", help="Stop after generating prompts + cloud animations")
    parser.add_argument("--render-only", nargs=2, metavar=("PROJECT_ID", "IMAGES_PATH"), help="Upload images and render final video for existing Modal project_id (or AUTO)")
    args = parser.parse_args()

    print("============================================================")
    print("   VOXFORGE STUDIO - MODAL CLOUD RUNNER (joybenny444)")
    print("============================================================\n", flush=True)

    vol = modal.Volume.from_name("voxforge-projects", create_if_missing=True)
    status_dict = modal.Dict.from_name("voxforge-status", create_if_missing=True)

    if args.render_only:
        raw_pid, raw_imgs = args.render_only
        folder = _clean_path(args.folder) if args.folder else Path.cwd()
        project_id = _resolve_project_id(raw_pid, folder)
        zip_path, is_tmp = _resolve_images_zip(_clean_path(raw_imgs))
        try:
            log(f"[3/4] Uploading {zip_path.name} to Modal Volume ({project_id})...")
            with vol.batch_upload(force=True) as batch:
                batch.put_file(str(zip_path), f"{project_id}/images.zip")
            log("[3/4] Images upload complete.")
        finally:
            if is_tmp and zip_path.exists():
                zip_path.unlink(missing_ok=True)
        log("[4/4] Launching 4 parallel Modal L4 GPUs (h264_nvenc)...")
        render_fn = modal.Function.from_name("voxforge-studio", "render_final_video_gpu")
        render_call = render_fn.spawn(project_id=project_id, images_zip_name="images.zip")
        render_res = _wait_with_live_progress(render_call, project_id, status_dict)
        out_local = folder / "final_video.mp4"
        _download_with_progress(vol, f"{project_id}/final_video.mp4", out_local, float(render_res["size_mb"]))
        _save_history(folder, project_id, video_url=render_res["video_url"])
        log(f"[VIDEO COMPLETE] Local: {out_local} | URL: {render_res['video_url']}")
        return

    raw_folder = args.folder or input("Enter folder path (audio + speech.json + script.txt): ")
    folder = _clean_path(raw_folder)
    if not folder.is_dir():
        log(f"[ERROR] Folder not found: {folder}")
        sys.exit(1)

    audio_path, speech_json_path, script_path = _find_input_files(folder)
    if not audio_path or not speech_json_path or not script_path:
        log(f"[ERROR] Missing required files in {folder}:")
        print(f"  Audio:       {audio_path}")
        print(f"  speech.json: {speech_json_path}")
        print(f"  script.txt:  {script_path}")
        sys.exit(1)

    if args.ratio is not None:
        animation_ratio = args.ratio
    else:
        ratio_raw = input("Animation ratio (0.5 for 50/50, Enter for 0.5): ").strip()
        animation_ratio = float(ratio_raw) if ratio_raw else 0.5

    if args.style is not None:
        style_id = args.style
    else:
        style_raw = input("Visual style ID (Enter for century_old_photograph): ").strip()
        style_id = style_raw or "century_old_photograph"

    language = args.lang or (input("Language code (en / de, Enter for en): ").strip() or "en")
    narrator_preset = args.narrator or (input("Narrator overlay (none / scholar_historian, Enter for none): ").strip() or "none")

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", folder.name).strip("_")[:36] or "project"
    project_id = f"{slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    log(f"[1/4] Project ID: {project_id}")
    log(f"[1/4] Uploading {audio_path.name} to Modal Volume...")

    with vol.batch_upload(force=True) as batch:
        batch.put_file(str(audio_path), f"{project_id}/{audio_path.name}")
    log(f"[1/4] Uploaded {audio_path.name}.")

    log("[2/4] Launching Stage 1-3 + up to 30 parallel CPU workers on Modal...")
    prepare_fn = modal.Function.from_name("voxforge-studio", "prepare_project_cloud")
    prep_call = prepare_fn.spawn(
        project_id=project_id,
        script_text=script_path.read_text(encoding="utf-8"),
        speech_json_text=speech_json_path.read_text(encoding="utf-8"),
        audio_filename=audio_path.name,
        style_id=style_id,
        animation_ratio=animation_ratio,
        language=language,
        narrator_preset=narrator_preset,
        map_style="imperial_atlas",
    )
    res = _wait_with_live_progress(prep_call, project_id, status_dict)

    local_prompts = folder / "image_prompts_only.txt"
    local_prompts.write_text(res["prompts_text"], encoding="utf-8")
    _save_history(folder, project_id, prompts_url=res["prompts_url"])

    print("\n============================================================")
    log("[PROMPTS READY]")
    print(f"  Project ID:    {project_id}")
    print(f"  Total Scenes:  {res['total_scenes']} | Still Prompts: {res['still_image_scenes']}")
    print(f"  Animations:    {res['map_videos']} maps, {res['stickadox_videos']} stickadox, {res['motion_videos']} motion")
    print(f"  Saved locally: {local_prompts}")
    print(f"  Download URL:  {res['prompts_url']}")
    print("============================================================\n", flush=True)

    if args.prepare_only:
        return

    while True:
        raw_imgs = input("Paste path to images .zip (or folder containing .zip / images): ")
        try:
            zip_path, is_tmp = _resolve_images_zip(_clean_path(raw_imgs))
            break
        except Exception as exc:
            log(f"[WARN] {exc}. Try again.")

    try:
        log(f"[3/4] Uploading {zip_path.name} to Modal Volume...")
        with vol.batch_upload(force=True) as batch:
            batch.put_file(str(zip_path), f"{project_id}/images.zip")
        log("[3/4] Images upload complete.")
    finally:
        if is_tmp and zip_path.exists():
            zip_path.unlink(missing_ok=True)

    log("[4/4] Launching 4 parallel Modal L4 GPUs (h264_nvenc)...")
    render_fn = modal.Function.from_name("voxforge-studio", "render_final_video_gpu")
    render_call = render_fn.spawn(project_id=project_id, images_zip_name="images.zip")
    render_res = _wait_with_live_progress(render_call, project_id, status_dict)

    out_local = folder / "final_video.mp4"
    _download_with_progress(vol, f"{project_id}/final_video.mp4", out_local, float(render_res["size_mb"]))
    _save_history(folder, project_id, video_url=render_res["video_url"])

    print("\n============================================================")
    log("[VIDEO COMPLETE]")
    print(f"  Local File:   {out_local}")
    print(f"  Download URL: {render_res['video_url']}")
    print(f"  Size:         {render_res['size_mb']} MB | Images bound: {render_res['images_bound']}")
    print("============================================================\n", flush=True)


if __name__ == "__main__":
    main()
