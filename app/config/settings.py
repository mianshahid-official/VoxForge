"""
User settings persistence using local JSON config.

Security rules:
- API keys live strictly in `.env` / environment variables or the user profile
  (`~/.promptbeast/settings.json`), NEVER written into any repository file.
- `load_settings()` is strictly read-only on disk (except backing up a
  corrupted file so it is never silently overwritten with empty defaults).
- `save_settings()` uses atomic write-temp + `os.replace()` so parallel
  Stage 3 workers cannot tear the JSON file.
"""
import json
import os
import shutil
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field
from app.config.constants import (
    DEFAULT_MODAL_API_URL,
    DEFAULT_MODEL,
    DEFAULT_MIN_DURATION,
    DEFAULT_PREFERRED_DURATION,
    DEFAULT_MAX_DURATION,
    DEFAULT_BATCH_SIZE,
)

_SAVE_LOCK = threading.Lock()
_SECRET_FIELDS = ("api_key", "api_keys", "gemini_api_key", "gemini_api_keys", "auth_token")


def load_project_dotenv() -> None:
    """Load key=value pairs from .env into os.environ without overriding existing env vars."""
    base_dir = Path(__file__).resolve().parent.parent.parent
    for env_path in (base_dir / ".env", Path.cwd() / ".env"):
        if not env_path.is_file():
            continue
        try:
            for raw_line in env_path.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                key, val = line.split("=", 1)
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key and val and key not in os.environ:
                    os.environ[key] = val
        except Exception:
            pass


def get_default_workspace_dir() -> Path:
    base_dir = Path(__file__).resolve().parent.parent.parent
    proj_dir = base_dir / "projects"
    proj_dir.mkdir(parents=True, exist_ok=True)
    return proj_dir


def _atomic_write_json(target: Path, payload: Dict[str, Any]) -> None:
    """Atomically write JSON to target via temp file in the same directory + os.replace."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(tmp_path), str(target))
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except Exception:
            pass
        raise


def _merge_env_keys(settings: "AppSettings") -> "AppSettings":
    """Populate empty key fields from environment/.env purely in memory."""
    if settings.api_key and not settings.api_keys:
        settings.api_keys = [settings.api_key.strip()]
    elif settings.api_keys:
        cleaned = [k.strip() for k in settings.api_keys if k and k.strip()]
        settings.api_keys = cleaned
        if cleaned and (not settings.api_key or settings.api_key not in cleaned):
            settings.api_key = cleaned[0]

    if not settings.api_keys:
        env_groq = (
            os.environ.get("GROQ_API_KEYS")
            or os.environ.get("GROQ_API_KEY")
            or os.environ.get("PROMPTBEAST_API_KEY")
        )
        if env_groq:
            k_list = [k.strip() for k in env_groq.split(",") if k.strip()]
            if k_list:
                settings.api_keys = k_list
                settings.api_key = k_list[0]

    if settings.gemini_api_key and not settings.gemini_api_keys:
        settings.gemini_api_keys = [settings.gemini_api_key.strip()]
    elif settings.gemini_api_keys:
        cleaned_g = [k.strip() for k in settings.gemini_api_keys if k and k.strip()]
        settings.gemini_api_keys = cleaned_g
        if cleaned_g and (not settings.gemini_api_key or settings.gemini_api_key not in cleaned_g):
            settings.gemini_api_key = cleaned_g[0]

    if not settings.gemini_api_keys:
        env_gem = os.environ.get("GEMINI_API_KEYS") or os.environ.get("GEMINI_API_KEY")
        if env_gem:
            g_list = [k.strip() for k in env_gem.split(",") if k.strip()]
            if g_list:
                settings.gemini_api_keys = g_list
                settings.gemini_api_key = g_list[0]

    if not settings.modal_api_url:
        env_url = os.environ.get("PROMPTBEAST_API_URL")
        if env_url:
            settings.modal_api_url = env_url

    if not settings.auth_token:
        env_token = os.environ.get("AUTH_TOKEN")
        if env_token:
            settings.auth_token = env_token

    return settings


class AppSettings(BaseModel):
    modal_api_url: str = Field(default="")
    api_key: Optional[str] = Field(default="")
    api_keys: List[str] = Field(default_factory=list)
    gemini_api_key: Optional[str] = Field(default="")
    gemini_api_keys: List[str] = Field(default_factory=list)
    gemini_model: str = Field(default="gemini-3.5-flash-lite")
    auth_token: Optional[str] = Field(default="")
    default_model: str = Field(default=DEFAULT_MODEL)
    default_subject_id: str = Field(default="history")
    default_visual_style_id: str = Field(default="zombie_survival")
    default_min_duration: float = Field(default=DEFAULT_MIN_DURATION)
    default_preferred_duration: float = Field(default=4.5)
    default_max_duration: float = Field(default=6.0)
    default_batch_size: int = Field(default=DEFAULT_BATCH_SIZE)
    workspace_directory: str = Field(default_factory=lambda: str(get_default_workspace_dir()))
    recent_projects: List[str] = Field(default_factory=list)
    auto_save_interval_seconds: int = Field(default=60)
    window_geometry: Optional[Dict[str, int]] = None


class SettingsManager:
    """Manages reading and writing application settings safely and atomically."""

    last_load_error: Optional[str] = None
    last_backup_path: Optional[str] = None

    @classmethod
    def get_settings_file_path(cls) -> Path:
        """Returns the user-profile settings path (outside the git repository)."""
        home_config = Path.home() / ".promptbeast" / "settings.json"
        home_config.parent.mkdir(parents=True, exist_ok=True)
        return home_config

    @classmethod
    def get_legacy_repo_settings_path(cls) -> Path:
        """Read-only legacy repo-local settings path (never written with secrets)."""
        base_dir = Path(__file__).resolve().parent.parent.parent
        return base_dir / "config" / "user_settings.json"

    @classmethod
    def _backup_corrupt_file(cls, corrupt_path: Path, exc: Exception) -> Optional[Path]:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = corrupt_path.with_name(f"{corrupt_path.name}.corrupt.{stamp}.bak")
        try:
            shutil.copy2(corrupt_path, backup_path)
            cls.last_backup_path = str(backup_path)
        except Exception:
            backup_path = None
        msg = (
            f"[SettingsManager] ERROR: Failed to parse settings file '{corrupt_path}': {exc}. "
            f"Original file was preserved (NOT overwritten)"
            + (f" and backed up to '{backup_path}'." if backup_path else ".")
        )
        cls.last_load_error = msg
        print(msg, file=sys.stderr, flush=True)
        return backup_path

    @classmethod
    def _sanitize_paths(cls, settings: AppSettings, default_ws: str) -> AppSettings:
        ws_path = str(settings.workspace_directory or "").strip()
        if (
            not ws_path
            or "v2promptbeast" in ws_path.lower()
            or "promptbeast_projects" in ws_path.lower()
            or not Path(ws_path).exists()
        ):
            settings.workspace_directory = default_ws

        clean_recents: List[str] = []
        for rp in settings.recent_projects:
            if rp and Path(rp).exists() and "v2promptbeast" not in rp.lower():
                clean_recents.append(str(Path(rp).resolve()))
        settings.recent_projects = clean_recents
        return settings

    @classmethod
    def load_settings(cls) -> AppSettings:
        """
        Loads settings without writing to any repository file.
        Merges `.env`/env API keys strictly in memory.
        On parse/validation failure, backs up the corrupt file, records & prints
        the error visibly, and NEVER overwrites the stored file with empty defaults.
        """
        load_project_dotenv()
        cls.last_load_error = None
        cls.last_backup_path = None

        default_ws = str(get_default_workspace_dir().resolve())
        profile_path = cls.get_settings_file_path()
        legacy_repo_path = cls.get_legacy_repo_settings_path()

        target_path: Optional[Path] = None
        if profile_path.exists():
            target_path = profile_path
        elif legacy_repo_path.exists():
            target_path = legacy_repo_path

        if target_path is None:
            return _merge_env_keys(AppSettings(workspace_directory=default_ws))

        try:
            with open(target_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError(f"Expected JSON object in {target_path}, got {type(data).__name__}")
            settings = AppSettings(**data)
            settings = cls._sanitize_paths(settings, default_ws)
            settings = _merge_env_keys(settings)
            return settings
        except Exception as exc:
            cls._backup_corrupt_file(target_path, exc)
            # Do NOT call save_settings() — preserve the file on disk untouched.
            return _merge_env_keys(AppSettings(workspace_directory=default_ws))

    @classmethod
    def save_settings(cls, settings: AppSettings) -> None:
        """Atomically persists full settings to the user profile (never writes secrets to the repo)."""
        target = cls.get_settings_file_path()
        payload = settings.model_dump()
        with _SAVE_LOCK:
            _atomic_write_json(target, payload)

    @classmethod
    def add_recent_project(cls, project_dir: str) -> None:
        settings = cls.load_settings()
        resolved = str(Path(project_dir).resolve())
        if resolved in settings.recent_projects:
            settings.recent_projects.remove(resolved)
        settings.recent_projects.insert(0, resolved)
        settings.recent_projects = settings.recent_projects[:10]
        cls.save_settings(settings)
