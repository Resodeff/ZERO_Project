import asyncio
import concurrent.futures
import io
import logging
import os
import speech_recognition as sr
import streamlit as st
from langdetect import detect
from brain.tts_edge import generate_edge_audio_to_path, tts_text_is_valid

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
    Dùng asyncio.run() khi thread không có loop đang chạy.
    Nếu đã có loop (ít gặp), chạy coroutine trong thread phụ with loop mới.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        print("[TTS] Không có event loop đang chạy → asyncio.run(...)")
        return asyncio.run(coro)
    else:
        print("[TTS] Phát hiện event loop đang chạy → chạy TTS trong ThreadPoolExecutor + asyncio.run")
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(coro)).result()


def text_to_speech(text) -> bytes or None:  # 🚀 ĐỔI KIỂU TRẢ VỀ ĐỂ TRẢ DATA VỀ CHO APP.PY
    # --- Debug đầu vào (terminal) ---
    raw = "" if text is None else str(text)
    print(f"Text to TTS: '{raw}'")
    print(f"[TTS] len(raw)={len(raw)}, len(strip)={len(raw.strip())}, type={type(text).__name__}")

    if not tts_text_is_valid(text):
        print("[TTS] Bỏ qua TTS: text rỗng")
        return None

    audio_file = None
    stripped = str(text).strip()
    try:
        lang_code = detect_language(stripped)
        if "vi" in lang_code.lower():
            lang_code = "vi"
        else:
            lang_code = "en"
            
        print(f"[TTS] Ngôn ngữ chuẩn hóa an toàn cho TTS: {lang_code}")

        try:
            audio_file = _run_coroutine_for_streamlit(
                generate_edge_audio_to_path(stripped, lang_code)
            )
            if audio_file is None:
                _streamlit_tts_error_toast()
                return None
        except Exception as e:
            print(f"=== Chi tiết lỗi TTS luồng Coroutine: {str(e)} ===")
            logger.exception("Edge/gTTS failed: %s", e)
            _streamlit_tts_error_toast()
            return None

        print(f"[TTS] File MP3 tạm thu được: {audio_file}")

        if not os.path.isfile(audio_file):
            _streamlit_tts_error_toast()
            return None

        file_size = os.path.getsize(audio_file)
        print(f"[TTS] Kích thước file tạm trên đĩa: {file_size} bytes")

        if file_size < 64:
            try: os.remove(audio_file)
            except: pass
            _streamlit_tts_error_toast()
            return None

        # 🧠 Đọc trực tiếp file thành bytes nạp vào RAM
        with open(audio_file, "rb") as f:
            audio_bytes = f.read()

        # 🧹 DỌN RÁC VẬT LÝ NGAY TRÊN Ổ CỨNG AN TOÀN
        try:
            os.remove(audio_file)
            print(f"[TTS] 🛡️ Đã dọn dẹp file tạm vật lý thành công: {audio_file}")
        except OSError as oe:
            logger.debug("Could not remove temp TTS file: %s", oe)

        # 🚀 TRẢ DATA BYTES VỀ CHO APP.PY XỬ LÝ HIỂN THỊ CỐ ĐỊNH
        print("[TTS] Chuyển giao bytes âm thanh thành công lên tầng UI")
        return audio_bytes

    except Exception as e:
        print(f"=== Chi tiết lỗi chung tại text_to_speech: {str(e)} ===")
        logger.exception("text_to_speech lỗi ngoài dự kiến: %s", e)
        _streamlit_tts_error_toast()
        if audio_file and os.path.isfile(audio_file):
            try: os.remove(audio_file)
            except: pass
        return None