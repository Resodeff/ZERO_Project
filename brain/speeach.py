import asyncio
import concurrent.futures
import io
import logging
import os

import speech_recognition as sr
import streamlit as st
from langdetect import detect

from brain.tts_edge import (
    generate_edge_audio_to_path,
    tts_text_is_valid,
)
from brain.tts_vieneu import generate_vieneu_audio_to_path

logger = logging.getLogger(__name__)


def detect_language(text):
    try:
        lang = detect(text)
        if lang == "vi":
            return "vi"
        return "en"
    except Exception:
        return "vi"


def speech_to_text(audio_bytes):
    r = sr.Recognizer()
    audio_data = sr.AudioFile(io.BytesIO(audio_bytes))

    with audio_data as source:
        audio = r.record(source)

    try:
        text = r.recognize_google(audio, language="vi-VN")
        return text
    except sr.UnknownValueError:
        return ""
    except sr.RequestError:
        st.error("Lỗi kết nối Google Speech API")
        return ""


def _streamlit_tts_error_toast() -> None:
    try:
        st.toast("Không thể phát âm thanh", icon="🔇")
    except Exception:
        st.caption("🔇 Không thể phát âm thanh")


def _run_coroutine_for_streamlit(coro):
    """
    Streamlit chạy script đồng bộ; edge-tts cần async.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        print("[TTS] Không có event loop → asyncio.run(...)")
        return asyncio.run(coro)
    else:
        print(
            "[TTS] Đã có event loop → chạy Edge-TTS trong thread phụ"
        )
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(
                lambda: asyncio.run(coro)
            ).result()


def text_to_speech(text) -> bytes | None:
    raw = "" if text is None else str(text)

    print(f"Text to TTS: '{raw}'")
    print(
        f"[TTS] len(raw)={len(raw)}, "
        f"len(strip)={len(raw.strip())}, "
        f"type={type(text).__name__}"
    )

    if not tts_text_is_valid(text):
        print("[TTS] Bỏ qua TTS: text rỗng")
        return None

    audio_file = None
    stripped = str(text).strip()

    try:
        lang_code = detect_language(stripped)
        lang_code = "vi" if "vi" in lang_code.lower() else "en"

        print(
            f"[TTS] Ngôn ngữ chuẩn hóa cho TTS: {lang_code}"
        )

        # VieNeu v3 Turbo chạy LOCAL bằng ONNX/CPU.
        # Không dùng GPU và không cần asyncio.
        audio_file = generate_vieneu_audio_to_path(stripped)

        if audio_file is not None:
            print(
                f"[TTS] Dùng VieNeu-TTS v3 Turbo "
                f"(local, ONNX/CPU) -> {audio_file}"
            )
        else:
            # Fallback giữ nguyên hệ thống Edge-TTS/gTTS.
            print(
                "[TTS] VieNeu CPU/ONNX không khả dụng "
                "-> fallback edge-tts/gTTS"
            )

            try:
                audio_file = _run_coroutine_for_streamlit(
                    generate_edge_audio_to_path(
                        stripped,
                        lang_code,
                    )
                )

                if audio_file is None:
                    _streamlit_tts_error_toast()
                    return None

            except Exception as e:
                print(
                    f"=== Lỗi TTS coroutine: {str(e)} ==="
                )
                logger.exception("Edge/gTTS failed: %s", e)
                _streamlit_tts_error_toast()
                return None

        print(f"[TTS] File audio tạm: {audio_file}")

        if not audio_file or not os.path.isfile(audio_file):
            _streamlit_tts_error_toast()
            return None

        file_size = os.path.getsize(audio_file)
        print(
            f"[TTS] Kích thước file tạm: {file_size} bytes"
        )

        if file_size < 64:
            try:
                os.remove(audio_file)
            except OSError:
                pass

            _streamlit_tts_error_toast()
            return None

        with open(audio_file, "rb") as f:
            audio_bytes = f.read()

        try:
            os.remove(audio_file)
            print(
                "[TTS] Đã dọn dẹp file audio tạm."
            )
        except OSError as oe:
            logger.debug(
                "Không xóa được file TTS tạm: %s",
                oe,
            )

        print("[TTS] Trả audio bytes lên UI")
        return audio_bytes

    except Exception as e:
        print(
            f"=== Lỗi chung tại text_to_speech: {str(e)} ==="
        )
        logger.exception(
            "text_to_speech lỗi ngoài dự kiến: %s",
            e,
        )
        _streamlit_tts_error_toast()

        if audio_file and os.path.isfile(audio_file):
            try:
                os.remove(audio_file)
            except OSError:
                pass

        return None
