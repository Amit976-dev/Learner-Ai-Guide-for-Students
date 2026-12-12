"""Talk to Google's Gemini vision models through the Gemini API (generateContent).

Get a free key at https://aistudio.google.com/apikey and put it in .env as GEMINI_API_KEY.
Docs: https://ai.google.dev/gemini-api/docs
"""
from __future__ import annotations

import time

import requests

from .apps import TargetApp
from .reviewer import SYSTEM_PROMPT, Feedback, ReviewError, parse_feedback


class GeminiClient:
    name = "Gemini"

    def __init__(self, api_key: str, base_url: str, model: str, level: str,
                 timeout: float = 30.0, fallback_models: list[str] | None = None) -> None:
        self.fallback_models = fallback_models or []
        self.last_model = model
        if not api_key:
            raise ReviewError(
                "GEMINI_API_KEY is not set. Create a free key at "
                "https://aistudio.google.com/apikey and put it in the .env file."
            )
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.level = level
        self.timeout = timeout
        self.name = f"Gemini ({model})"
        self.session = requests.Session()
        # Key goes in a header, never in the URL, so it can't end up in logs.
        self.session.headers.update({
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        })

    def review(self, image_data_url: str, app: TargetApp, window_title: str,
               previous_title: str = "") -> Feedback:
        system = SYSTEM_PROMPT.format(level=self.level, app=app.label, focus=app.focus)
        user_text = f"Window title: {window_title!r}. Review this screen."
        if previous_title:
            user_text += (
                f" Last time you flagged: {previous_title!r}. If that is fixed, "
                "say nothing about it."
            )
        header, b64 = image_data_url.split(",", 1)
        mime = header.split(":", 1)[-1].split(";", 1)[0] or "image/jpeg"
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{
                "role": "user",
                "parts": [
                    {"inlineData": {"mimeType": mime, "data": b64}},
                    {"text": user_text},
                ],
            }],
        }
        # Try the chosen model first; if Google is overloaded (503/500) or the
        # free quota for that model is used up (429), retry and then fall back.
        last_error = "Gemini did not answer."
        for model in [self.model] + [m for m in self.fallback_models if m != self.model]:
            for attempt in range(2):
                status, result = self._call(model, body)
                if status == 200:
                    return result
                if status in (401, 403):
                    raise ReviewError("Gemini rejected the API key. Check GEMINI_API_KEY in .env "
                                      "(create one at https://aistudio.google.com/apikey).")
                last_error = result
                if status in (500, 502, 503, 504, 0) and attempt == 0:
                    time.sleep(1.5)
                    continue
                break   # 404 / 429 / other: go to the next model
        raise ReviewError(f"{last_error} Will try again on the next pause.")

    def _call(self, model: str, body: dict) -> tuple[int, "Feedback | str"]:
        body = dict(body)
        config = {"temperature": 0.2, "responseMimeType": "application/json"}
        if "flash-lite" not in model and model.startswith("gemini-3"):
            config["thinkingConfig"] = {"thinkingLevel": "low"}   # faster answers
        body["generationConfig"] = config
        url = f"{self.base_url}/models/{model}:generateContent"
        try:
            resp = self.session.post(url, json=body, timeout=self.timeout)
        except requests.Timeout:
            return 0, f"Gemini ({model}) took longer than {int(self.timeout)}s."
        except requests.RequestException as exc:
            return 0, f"Network error talking to Gemini: {type(exc).__name__}."
        if resp.status_code == 200:
            self.last_model = model
            return 200, parse_feedback(_extract_text(resp.json()))
        if resp.status_code == 404:
            return 404, f"Gemini model '{model}' not found (check GEMINI_MODEL in .env)."
        if resp.status_code == 429:
            return 429, "Gemini free-tier limit reached (429). Raise MIN_CALL_INTERVAL in .env."
        if resp.status_code in (500, 502, 503, 504):
            return resp.status_code, "Gemini is busy right now (Google server overload)."
        return resp.status_code, f"Gemini API error {resp.status_code}: {_error_message(resp)}"


def _error_message(resp: requests.Response) -> str:
    try:
        return str(resp.json().get("error", {}).get("message", ""))[:300]
    except ValueError:
        return resp.text[:300]


def _extract_text(data: dict) -> str:
    chunks: list[str] = []
    for cand in data.get("candidates", []) or []:
        for part in (cand.get("content") or {}).get("parts", []) or []:
            if part.get("text") and not part.get("thought"):
                chunks.append(part["text"])
        if chunks:
            break
    return "\n".join(chunks)
