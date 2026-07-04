import logging
import ollama
from langchain_community.llms import Ollama
from brain.model_config import get_chat_model_id, normalize_ollama_model_id

OLLAMA_STARTUP_HINT_VI = (
	"Chưa kết nối được Ollama hoặc thiếu model. "
	"Vui lòng bật Ollama và chạy `ollama pull <tên_model>`."
)


class OllamaStartupError(Exception):
	"""Ollama không chạy, không gọi được API, hoặc model chat chưa được pull."""


def _installed_model_names(list_response) -> list[str]:
	if list_response is None:
		return []
	models = getattr(list_response, "models", None)
	if not models:
		return []
	out: list[str] = []
	for m in models:
		if isinstance(m, dict):
			name = m.get("model") or m.get("name") or ""
		else:
			name = getattr(m, "model", None) or getattr(m, "name", None) or ""
		name = str(name).strip()
		if name:
			out.append(name)
	return out


def _model_is_installed(requested: str, installed: list[str]) -> bool:
	req = requested.lower().strip()
	if not req:
		return False
	for n in installed:
		nl = n.lower()
		if nl == req or nl.startswith(req + ":"):
			return True
	return False


def verify_ollama_and_model(model_id: str) -> None:
	"""Gọi API Ollama; nếu không có daemon hoặc thiếu model thì raise OllamaStartupError."""
	try:
		lr = ollama.list()
	except ConnectionError as e:
		logging.warning("Ollama không kết nối được: %s", e)
		raise OllamaStartupError(OLLAMA_STARTUP_HINT_VI) from None
	except Exception as e:
		logging.exception("Lỗi khi gọi ollama.list(): %s", e)
		raise OllamaStartupError(OLLAMA_STARTUP_HINT_VI) from e

	names = _installed_model_names(lr)
	if not _model_is_installed(model_id, names):
		msg = (
			f"Model `{model_id}` chưa có trong Ollama. "
			f"Vui lòng chạy: `ollama pull {model_id}`."
		)
		logging.warning(msg)
		raise OllamaStartupError(msg)


def load_brain(model_name=None):
	if model_name is None:
		resolved = get_chat_model_id()
	else:
		resolved = normalize_ollama_model_id(model_name)
	print(f"...đang khởi động ZERO...")
	print(f"áp dụng model: {resolved}")
	try:
		verify_ollama_and_model(resolved)
	except OllamaStartupError:
		raise
	except Exception as e:
		logging.exception("verify_ollama_and_model: %s", e)
		raise OllamaStartupError(OLLAMA_STARTUP_HINT_VI) from e
	return Ollama(model=resolved, temperature=0.7)
