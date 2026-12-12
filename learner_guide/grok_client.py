"""Talk to xAI's Grok vision model through the Responses API.

Docs: https://docs.x.ai/developers/model-capabilities/images/understanding
"""
from __future__ import annotations

import requests

from .apps import TargetApp
from .reviewer import SYSTEM_PROMPT, Feedback, ReviewError, parse_feedback

GrokError = ReviewError


class GrokClient:
    name = "Grok"

    def __init__(self, api_key: str, base_url: str, model: str, level: str) -> None:
        if not api_key:
            raise GrokError(
                "XAI_API_KEY is not set. Create a key at https://console.x.ai and put it "
                "in your environment or in the .env file."
            )
        self.base_url = base_url
        self.model = model
        self.level = level
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {api_key}",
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
        body = {
            "model": self.model,
            "input": [
                {"role": "system", "content": system},
                {"role": "user", "content": [
                    {"type": "input_image", "image_url": image_data_url},
                    {"type": "input_text", "text": user_text},
                ]},
            ],
            "store": False,
        }
        try:
            resp = self.session.post(f"{self.base_url}/responses", json=body, timeout=90)
        except requests.RequestException as exc:
            raise GrokError(f"Network error talking to Grok: {exc}") from exc
        if resp.status_code == 401:
            raise GrokError("Grok rejected the API key (401). Check XAI_API_KEY.")
        if resp.status_code == 429:
            raise GrokError("Grok rate or credit limit hit (429). Raise MIN_CALL_INTERVAL, add credits, "
                            "or set PROVIDER=ollama in .env to use a free local model.")
        if resp.status_code >= 400:
            raise GrokError(f"Grok API error {resp.status_code}: {resp.text[:300]}")
        return parse_feedback(_extract_text(resp.json()))


def _extract_text(data: dict) -> str:
    if isinstance(data.get("output_text"), str):
        return data["output_text"]
    chunks: list[str] = []
    for item in data.get("output", []) or []:
        if item.get("type") != "message":
            continue
        for part in item.get("content", []) or []:
            if part.get("type") in ("output_text", "text") and part.get("text"):
                chunks.append(part["text"])
    # Fallback for a Chat Completions-shaped answer.
    if not chunks and data.get("choices"):
        chunks.append(data["choices"][0].get("message", {}).get("content", ""))
    return "\n".join(chunks)
