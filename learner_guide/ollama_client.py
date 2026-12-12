"""Run a vision model locally and for free with Ollama (https://ollama.com).

Nothing leaves your computer. Uses Ollama's /api/chat endpoint.
"""
from __future__ import annotations

import requests

from .apps import TargetApp
from .reviewer import SYSTEM_PROMPT, Feedback, ReviewError, parse_feedback


class OllamaClient:
    name = "local model"

    def __init__(self, host: str, model: str, level: str, timeout: float,
                 num_ctx: int = 8192) -> None:
        self.host = host.rstrip("/")
        self.model = model
        self.level = level
        self.timeout = timeout
        self.num_ctx = num_ctx
        self.session = requests.Session()
        self.name = f"local model ({model})"

    def check_ready(self) -> None:
        """Fail early, with a clear message, if Ollama or the model is missing."""
        try:
            resp = self.session.get(f"{self.host}/api/tags", timeout=5)
            resp.raise_for_status()
        except requests.RequestException as exc:
            raise ReviewError(
                f"Can't reach Ollama at {self.host}. Install it from https://ollama.com "
                "and make sure it is running (open the Ollama app, or run `ollama serve`)."
            ) from exc
        names = {m.get("name", "") for m in resp.json().get("models", [])}
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        if wanted not in names and self.model not in names:
            raise ReviewError(
                f"The model '{self.model}' isn't downloaded yet. Run:  ollama pull {self.model}"
            )

    def review(self, image_data_url: str, app: TargetApp, window_title: str,
               previous_title: str = "") -> Feedback:
        system = SYSTEM_PROMPT.format(level=self.level, app=app.label, focus=app.focus)
        user_text = f"Window title: {window_title!r}. Review this screen."
        if previous_title:
            user_text += (
                f" Last time you flagged: {previous_title!r}. If that is fixed, "
                "say nothing about it."
            )
        image_b64 = image_data_url.split(",", 1)[-1]   # Ollama wants raw base64
        body = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user_text, "images": [image_b64]},
            ],
            "stream": False,
            "format": "json",
            "keep_alive": "15m",   # keep the model in memory between reviews
            "options": {"temperature": 0.2, "num_ctx": self.num_ctx},
        }
        try:
            resp = self.session.post(f"{self.host}/api/chat", json=body, timeout=self.timeout)
        except requests.Timeout as exc:
            raise ReviewError(
                f"The local model took longer than {int(self.timeout)}s. Try a smaller model "
                "(e.g. qwen3-vl:2b), a lower MAX_IMAGE_SIDE, or a higher OLLAMA_TIMEOUT."
            ) from exc
        except requests.RequestException as exc:
            raise ReviewError(
                f"Can't reach Ollama at {self.host}. Is the Ollama app running?"
            ) from exc
        if resp.status_code == 404:
            raise ReviewError(f"Model not found. Run:  ollama pull {self.model}")
        if resp.status_code >= 400:
            raise ReviewError(f"Ollama error {resp.status_code}: {resp.text[:300]}")
        content = resp.json().get("message", {}).get("content", "")
        return parse_feedback(content)
