"""Centralized paths, tolerant .env loading, and Gemini client helpers."""
from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv

_WORKSPACE_MARKERS = ("comic-search", "audios", "projects", "generated_videos")
_AGENT_CONTAINER_NAMES = {".agents", ".agent", "_agents", "_agent", ".claude", ".github", ".cursor"}


def _detect_workspace_root(skill_root: Path) -> Path:
    """Resolve the workspace root whether the skill lives at root, .agents/skills/, or globally."""
    override = os.environ.get("COMIC_VIRAL_WORKSPACE_ROOT", "").strip()
    if override:
        cand = Path(override).expanduser().resolve()
        if cand.is_dir():
            return cand

    # 1) Walk up ancestors looking for workspace markers (handles .agents/skills/<name>/, .claude/skills/<name>/, etc.).
    for parent in skill_root.parents[:5]:
        hits = sum(1 for marker in _WORKSPACE_MARKERS if (parent / marker).exists())
        if hits >= 2:
            return parent

    # 2) Standard Agent Skills container layout: <workspace>/<agent-dir>/skills/<skill-name>/.
    if skill_root.parent.name == "skills" and len(skill_root.parents) >= 3:
        if skill_root.parents[1].name in _AGENT_CONTAINER_NAMES:
            return skill_root.parents[2]

    # 3) If installed globally (~/.agents/skills/<name>/), use CWD when it looks like a workspace.
    cwd = Path.cwd().resolve()
    if any((cwd / marker).exists() for marker in _WORKSPACE_MARKERS):
        return cwd

    return skill_root.parent


SKILL_ROOT = Path(__file__).resolve().parents[2]
WORKSPACE_ROOT = _detect_workspace_root(SKILL_ROOT)
COMIC_SEARCH_DIR = WORKSPACE_ROOT / "comic-search"
COMIC_SEARCH_SCRIPT = COMIC_SEARCH_DIR / "cli.py"
PROJECTS_ROOT = WORKSPACE_ROOT / "projects"
GENERATED_VIDEOS_DIR = WORKSPACE_ROOT / "generated_videos"
ENGINE_DIR = SKILL_ROOT / "engine"
ASSETS_AUDIO_DIR = SKILL_ROOT / "assets" / "audio"
AUDIO_MANIFEST_PATH = ASSETS_AUDIO_DIR / "manifest.json"
WORKSPACE_AUDIOS_DIR = WORKSPACE_ROOT / "audios"
MUSIC_DIR = WORKSPACE_AUDIOS_DIR / "music"
SFX_DIR = WORKSPACE_AUDIOS_DIR / "sfx"
WORKSPACE_AUDIO_MANIFEST = WORKSPACE_AUDIOS_DIR / "manifest.json"

_KEY_ALIASES = {
    "gemini_api_key": "GEMINI_API_KEY",
    "google_api_key": "GEMINI_API_KEY",
    "elevenlabs_api_key": "ELEVENLABS_API_KEY",
    "openai_api_key": "OPENAI_API_KEY",
    "azure_speech_key": "AZURE_SPEECH_KEY",
    "azure_speech_region": "AZURE_SPEECH_REGION",
    "kokoro_model_path": "KOKORO_MODEL_PATH",
    "kokoro_voices_path": "KOKORO_VOICES_PATH",
    "youtube_api_key": "YOUTUBE_API_KEY",
    "hf_token": "HF_TOKEN",
    "huggingface_token": "HF_TOKEN",
}

_LOADED = False


def _parse_tolerant_env(env_path: Path) -> None:
    """Support both KEY=VALUE and non-standard 'key: value' lines (case-insensitive)."""
    if not env_path.is_file():
        return
    try:
        content = env_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        sep_match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*([:=])\s*(.*)$", line)
        if not sep_match:
            continue
        raw_key, _sep, raw_val = sep_match.groups()
        val = raw_val.strip().strip('"').strip("'")
        if not val:
            continue
        canonical = _KEY_ALIASES.get(raw_key.lower(), raw_key.upper())
        if canonical not in os.environ or not os.environ[canonical]:
            os.environ[canonical] = val
        if raw_key not in os.environ:
            os.environ[raw_key] = val


def load_env(extra_paths: list[Path] | None = None) -> None:
    """Load environment variables from workspace, skill, and optional extra .env files."""
    global _LOADED
    if _LOADED and not extra_paths:
        return
    candidates = [
        WORKSPACE_ROOT / ".env",
        SKILL_ROOT / ".env",
        *(extra_paths or []),
    ]
    import logging

    dotenv_logger = logging.getLogger("dotenv.main")
    prev_level = dotenv_logger.level
    dotenv_logger.setLevel(logging.ERROR)
    try:
        for path in candidates:
            if path.is_file():
                load_dotenv(dotenv_path=path, override=False)
                _parse_tolerant_env(path)
    finally:
        dotenv_logger.setLevel(prev_level)
    _LOADED = True


def get_api_key(name: str, required: bool = False) -> str | None:
    """Fetch an environment variable or API key cleanly without printing its value."""
    load_env()
    canonical = _KEY_ALIASES.get(name.lower(), name.upper())
    val = os.environ.get(canonical) or os.environ.get(name) or os.environ.get(name.lower())
    if val:
        val = val.strip()
    if required and not val:
        raise RuntimeError(
            f"Environment variable '{canonical}' is not set. "
            f"Add it to {WORKSPACE_ROOT / '.env'} (see {SKILL_ROOT / '.env.example'})."
        )
    return val or None


def get_gemini_client(v1beta: bool = True, timeout_ms: int | None = None):
    """Instantiate google.genai.Client using GEMINI_API_KEY and optional v1beta."""
    from google import genai

    api_key = get_api_key("GEMINI_API_KEY", required=True)
    http_options: dict = {}
    if v1beta:
        http_options["api_version"] = "v1beta"
    if timeout_ms is not None:
        http_options["timeout"] = timeout_ms
    kwargs: dict = {"api_key": api_key}
    if http_options:
        kwargs["http_options"] = http_options
    return genai.Client(**kwargs)


def resolve_project_dir(project_arg: str | Path) -> Path:
    """Resolve --project path relative to CWD or WORKSPACE_ROOT/projects."""
    raw = Path(project_arg)
    if raw.is_absolute():
        return raw
    if raw.exists() or len(raw.parts) > 1:
        return (Path.cwd() / raw).resolve()
    return (PROJECTS_ROOT / raw).resolve()


def to_posix_rel(path: Path, base: Path) -> str:
    """Return POSIX relative path string if inside base, else normalized absolute POSIX."""
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def slugify(text: str) -> str:
    """Convert text to a safe lowercase slug for filenames and IDs."""
    import unicodedata

    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = normalized.encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", ascii_text).strip("-").lower()
    return slug or "item"


def sanitize_folder_name(text: str) -> str:
    """Sanitize a comic title for cross-platform directory names."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or "Untitled_Comic"


def next_version_dir(base_folder: Path) -> Path:
    """Return next available v1, v2, v3... subdirectory inside base_folder."""
    base_folder.mkdir(parents=True, exist_ok=True)
    max_v = 0
    for child in base_folder.iterdir():
        if child.is_dir():
            m = re.fullmatch(r"v(\d+)", child.name.lower())
            if m:
                max_v = max(max_v, int(m.group(1)))
    return base_folder / f"v{max_v + 1}"
