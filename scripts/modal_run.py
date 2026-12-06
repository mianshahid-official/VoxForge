"""
Interactive Modal Cloud Runner for VoxForge Studio (joybenny444).
1. Takes a folder with audio + speech.json + script.txt
2. Runs Stage 1-3 + parallel CPU map/motion/Stickadox workers on Modal
3. Saves & prints the download link for image_prompts_only.txt
4. Waits for you to provide the images .zip (or folder with .zip/images)
5. Uploads images, renders final_video.mp4 on Modal T4 GPU, and gives you the download link + local copy
"""
from __future__ import annotations

import os
import re
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

os.environ["MODAL_PROFILE"] = "joybenny444"

import modal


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


def main():
    import argparse

    parser = argparse.ArgumentParser(description="VoxForge Studio - Modal Cloud Runner")
    parser.add_argument("folder", nargs="?", help="Folder containing audio, speech.json, script.txt")
    parser.add_argument("--ratio", type=float, default=None, help="Animation ratio (e.g. 0.5 for 50/50)")
    parser.add_argument("--style", default=None, help="Visual style ID (e.g. century_old_photograph)")
    parser.add_argument("--prepare-only", action="store_true", help="Stop after generating prompts + cloud animations")
    parser.add_argument("--render-only", nargs=2, metavar=("PROJECT_ID", "IMAGES_PATH"), help="Upload images and render final video for existing Modal project_id")
    args = parser.parse_args()

    print("============================================================")
    print("   VOXFORGE STUDIO - MODAL CLOUD RUNNER (joybenny444)")
    print("============================================================\n")

    vol = modal.Volume.from_name("voxforge-projects", create_if_missing=True)

    if args.render_only:
        project_id, raw_imgs = args.render_only
        folder = _clean_path(args.folder) if args.folder else Path.cwd()
        zip_path, is_tmp = _resolve_images_zip(_clean_path(raw_imgs))
        try:
            print(f"[3/4] Uploading {zip_path.name} to Modal Volume ({project_id})...")
            with vol.batch_upload(force=True) as batch:
                batch.put_file(str(zip_path), f"{project_id}/images.zip")
        finally:
            if is_tmp and zip_path.exists():
                zip_path.unlink(missing_ok=True)
        print("[4/4] Rendering final_video.mp4 across 4 parallel Modal L4 GPUs (h264_nvenc)...")
        render_fn = modal.Function.from_name("voxforge-studio", "render_final_video_gpu")
        render_res = render_fn.remote(project_id=project_id, images_zip_name="images.zip")
        out_local = folder / "final_video.mp4"
        print(f"Downloading final_video.mp4 ({render_res['size_mb']} MB) to {out_local}...")
        with open(out_local, "wb") as f:
            for chunk in vol.read_file(f"{project_id}/final_video.mp4"):
                f.write(chunk)
        print(f"\n[VIDEO COMPLETE] Local: {out_local} | URL: {render_res['video_url']}")
        return

    raw_folder = args.folder or input("Enter folder path (audio + speech.json + script.txt): ")
    folder = _clean_path(raw_folder)
    if not folder.is_dir():
        print(f"[ERROR] Folder not found: {folder}")
        sys.exit(1)

    audio_path, speech_json_path, script_path = _find_input_files(folder)
    if not audio_path or not speech_json_path or not script_path:
        print(f"[ERROR] Missing required files in {folder}:")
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

    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", folder.name).strip("_")[:36] or "project"
    project_id = f"{slug}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    print(f"\n[1/4] Project ID: {project_id}")
    print(f"      Uploading {audio_path.name} to Modal Volume...")

    with vol.batch_upload(force=True) as batch:
        batch.put_file(str(audio_path), f"{project_id}/{audio_path.name}")

    print("[2/4] Running Stage 1-3 + up to 30 parallel CPU workers on Modal...")
    prepare_fn = modal.Function.from_name("voxforge-studio", "prepare_project_cloud")
    res = prepare_fn.remote(
        project_id=project_id,
        script_text=script_path.read_text(encoding="utf-8"),
        speech_json_text=speech_json_path.read_text(encoding="utf-8"),
        audio_filename=audio_path.name,
        style_id=style_id,
        animation_ratio=animation_ratio,
    )

    local_prompts = folder / "image_prompts_only.txt"
    local_prompts.write_text(res["prompts_text"], encoding="utf-8")

    print("\n============================================================")
    print("  [PROMPTS READY]")
    print(f"  Project ID:    {project_id}")
    print(f"  Total Scenes:  {res['total_scenes']} | Still Prompts: {res['still_image_scenes']}")
    print(f"  Animations:    {res['map_videos']} maps, {res['stickadox_videos']} stickadox, {res['motion_videos']} motion")
    print(f"  Saved locally: {local_prompts}")
    print(f"  Download URL:  {res['prompts_url']}")
    print("============================================================\n")

    if args.prepare_only:
        return

    while True:
        raw_imgs = input("Paste path to images .zip (or folder containing .zip / images): ")
        try:
            zip_path, is_tmp = _resolve_images_zip(_clean_path(raw_imgs))
            break
        except Exception as exc:
            print(f"[WARN] {exc}. Try again.\n")

    try:
        print(f"\n[3/4] Uploading {zip_path.name} to Modal Volume...")
        with vol.batch_upload(force=True) as batch:
            batch.put_file(str(zip_path), f"{project_id}/images.zip")
    finally:
        if is_tmp and zip_path.exists():
            zip_path.unlink(missing_ok=True)

    print("[4/4] Rendering final_video.mp4 on Modal T4 GPU (h264_nvenc)...")
    render_fn = modal.Function.from_name("voxforge-studio", "render_final_video_gpu")
    render_res = render_fn.remote(project_id=project_id, images_zip_name="images.zip")

    out_local = folder / "final_video.mp4"
    print(f"Downloading final_video.mp4 ({render_res['size_mb']} MB) to {out_local}...")
    with open(out_local, "wb") as f:
        for chunk in vol.read_file(f"{project_id}/final_video.mp4"):
            f.write(chunk)

    print("\n============================================================")
    print("  [VIDEO COMPLETE]")
    print(f"  Local File:   {out_local}")
    print(f"  Download URL: {render_res['video_url']}")
    print(f"  Size:         {render_res['size_mb']} MB | Images bound: {render_res['images_bound']}")
    print("============================================================\n")


if __name__ == "__main__":
    main()
