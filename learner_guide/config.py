"""Settings, read from environment variables (or a local .env file).

The Grok API key is NEVER hardcoded. Set XAI_API_KEY in your environment
or in a .env file next to run.py (see .env.example).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _load_dotenv() -> None:
    """Minimal .env loader so python-dotenv is not required."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # Which AI looks at the screen: "grok" (xAI cloud API) or "ollama" (free, local).
    # If not set: Grok when XAI_API_KEY is present, otherwise Ollama.
    provider: str = "ollama"

    # Ollama (local) settings
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen3-vl:4b-instruct"
    # CPU-only machines can take a minute or more per screenshot.
    ollama_timeout: float = 300.0
    ollama_num_ctx: int = 8192

    # Gemini (Google) settings. Free key: https://aistudio.google.com/apikey
    gemini_api_key: str = ""
    gemini_base_url: str = "https://generativelanguage.googleapis.com/v1beta"
    gemini_model: str = "gemini-3.5-flash-lite"
    # Used when the main model is overloaded or out of free quota (all ~4 s per check).
    gemini_fallback_models: list[str] = field(default_factory=lambda: [
        "gemini-3.1-flash-lite", "gemini-3.6-flash"])

    # Grok (xAI) settings
    api_key: str = ""
    base_url: str = "https://api.x.ai/v1"
    model: str = "grok-4.7"

    # How often we look at the screen (seconds). Cheap, local only.
    poll_interval: float = 2.0
    # The screen must stay unchanged this long before we ask Grok
    # (so we review code after the learner pauses, not mid-keystroke).
    settle_seconds: float = 4.0
    # Never call Grok more often than this (seconds). Controls cost.
    min_call_interval: float = 20.0
    # How different the screen must be (0-255 mean pixel diff on a tiny
    # thumbnail) to count as "changed".
    change_threshold: float = 2.0
    # Longest side of the image sent to the model, in pixels.
    # Default: 1600 for Grok, 1024 for local models (smaller = much faster on CPU).
    max_image_side: int = 1600

    # Learner level shapes how explanations are written.
    learner_level: str = "beginner"

    # Window titles containing any of these words are never captured.
    blocked_title_words: list[str] = field(default_factory=lambda: [
        "password", "passwort", "login", "sign in", "bank", ".env",
        "secret", "credential", "private key",
    ])

    # Save each screenshot sent to Grok into ./debug_captures (off by default).
    debug_save: bool = False

    # When the end-of-day report pops up (24-hour HH:MM, local time).
    day_end_time: str = "20:00"

    @classmethod
    def load(cls) -> "Settings":
        _load_dotenv()
        s = cls()
        s.api_key = os.environ.get("XAI_API_KEY", "").strip()
        s.base_url = os.environ.get("XAI_BASE_URL", s.base_url).rstrip("/")
        s.model = os.environ.get("GROK_MODEL", s.model)
        s.poll_interval = _env_float("POLL_INTERVAL", s.poll_interval)
        s.settle_seconds = _env_float("SETTLE_SECONDS", s.settle_seconds)
        s.min_call_interval = _env_float("MIN_CALL_INTERVAL", s.min_call_interval)
        s.change_threshold = _env_float("CHANGE_THRESHOLD", s.change_threshold)
        s.gemini_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        s.gemini_base_url = os.environ.get("GEMINI_BASE_URL", s.gemini_base_url).rstrip("/")
        s.gemini_model = os.environ.get("GEMINI_MODEL", s.gemini_model)
        fb = os.environ.get("GEMINI_FALLBACK_MODELS", ",".join(s.gemini_fallback_models))
        s.gemini_fallback_models = [m.strip() for m in fb.split(",") if m.strip()]
        provider = os.environ.get("PROVIDER", "").strip().lower()
        s.provider = provider or ("gemini" if s.gemini_api_key
                                  else "grok" if s.api_key else "ollama")
        s.ollama_host = os.environ.get("OLLAMA_HOST_URL", s.ollama_host)
        s.ollama_model = os.environ.get("OLLAMA_MODEL", s.ollama_model)
        s.ollama_timeout = _env_float("OLLAMA_TIMEOUT", s.ollama_timeout)
        s.ollama_num_ctx = int(_env_float("OLLAMA_NUM_CTX", s.ollama_num_ctx))
        default_side = 1024 if s.provider == "ollama" else 1600
        s.max_image_side = int(_env_float("MAX_IMAGE_SIDE", default_side))
        if s.provider == "gemini":
            # Fast cloud model: react sooner after the learner pauses.
            s.poll_interval = _env_float("POLL_INTERVAL", 1.0)
            s.settle_seconds = _env_float("SETTLE_SECONDS", 2.0)
            s.min_call_interval = _env_float("MIN_CALL_INTERVAL", 8.0)
        s.learner_level = os.environ.get("LEARNER_LEVEL", s.learner_level)
        extra = os.environ.get("BLOCKED_TITLE_WORDS", "")
        if extra:
            s.blocked_title_words += [w.strip().lower() for w in extra.split(",") if w.strip()]
        s.debug_save = _env_bool("DEBUG_SAVE", s.debug_save)
        s.day_end_time = os.environ.get("DAY_END_TIME", s.day_end_time).strip()
        return s
