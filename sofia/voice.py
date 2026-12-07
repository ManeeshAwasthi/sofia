"""Voiceover with Gemini text-to-speech (optional). Recorded files in voice/ work too."""

import base64
import json

from . import brief as briefs
from .core import AgentError, http_json, settings

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"


def speak(draft, overwrite=False):
    brief = briefs.load(draft)
    key = draft.brand.secret("GEMINI_API_KEY")
    voice = draft.brand.kit().get("voice_name", "Kore")
    made = []
    for i, shot in enumerate(brief["shots"], 1):
        line = shot["voiceover"].strip()
        target = draft.path("voice") / f"shot-{i:02d}.wav"
        if not line or (target.exists() and not overwrite):
            continue
        body = {"model": settings()["tts_model"],
                "input": [{"type": "user_input", "content": [{"type": "text", "text": line}]}],
                "response_format": {"type": "audio"},
                "generation_config": {"speech_config": [{"voice": voice}]}}
        reply = http_json(URL, method="POST", data=json.dumps(body).encode(), hide=(key,),
                          headers={"x-goog-api-key": key, "Content-Type": "application/json"})
        audio = next((c.get("data") for s in reply.get("steps", []) if s.get("type") == "model_output"
                      for c in s.get("content", []) if c.get("type") == "audio"), None)
        if not audio:
            raise AgentError("The speech service returned no audio.")
        target.write_bytes(base64.b64decode(audio))
        made.append(target.name)
    if made:
        draft.update("voice generated", ai_voice=True)
    return made
