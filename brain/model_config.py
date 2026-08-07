import json
from pathlib import Path
from typing import Optional

_DEFAULT_CHAT_MODEL = "llama3"
_VISION_MODEL = "qwen3-vl:4b"
_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"

def normalize_ollama_model_id(name: Optional[str]) -> str:
    if name is None:
        return _DEFAULT_CHAT_MODEL
    s = str(name).strip()
    return s.lower() if s else _DEFAULT_CHAT_MODEL

def get_chat_model_id() -> str:
    try:
        raw = json.loads(_CONFIG_PATH.read_text(encoding="utf-8")).get("selected_model")
    except (OSError, json.JSONDecodeError, TypeError):
        raw = None
    if not raw:
        return _DEFAULT_CHAT_MODEL
    return normalize_ollama_model_id(raw)

def get_vision_model_id() -> str:
    return normalize_ollama_model_id(_VISION_MODEL)
