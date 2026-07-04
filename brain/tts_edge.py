"""Edge TTS: validation + file tạm an toàn (Tích hợp Fallback gTTS chống crash Streamlit)."""
import logging
import os
import tempfile
import uuid
import edge_tts
from gtts import gTTS  # Thư viện cứu hộ khi Microsoft Edge chặn kết nối

logger = logging.getLogger(__name__)

def tts_text_is_valid(text) -> bool:
    if text is None:
        return False
    s = str(text).strip()
    if not s:
        return False
    for ch in s:
        if ch.isalnum():
            return True
    return False

async def generate_edge_audio_to_path(text: str, lang_code: str) -> str:
    text_str = str(text).strip()
    
    # 🚀 BƯỚC 1: Chuẩn hóa chuỗi thời gian & làm sạch ký tự đặc biệt phá cú pháp
    if "Bây giờ là:" in text_str and lang_code == "vi":
        try:
            text_str = text_str.replace("[", "").replace("]", "").replace("(", "").replace(")", "")
            text_str = text_str.replace(":", " giờ ").replace("/", " tháng ")
            text_str = text_str.replace(" 2026", " năm 2026")
        except Exception as e:
            logger.debug("Lỗi convert chuỗi thời gian: %s", e)

    text_str = text_str.replace("*", "").replace("#", "").replace("-", "").strip()
    
    print(f"[TTS/edge] Tiến trình khởi tạo: len={len(text_str)}, lang={lang_code!r}")
    print(f"[TTS/edge] Preview text: {text_str[:200]!r}")

    # Cấu hình Voice cho cả 2 engine
    if lang_code == "vi":
        edge_voice = "vi-VN-HoaiAnNeural"
        gtts_lang = "vi"
    else:
        edge_voice = "en-US-ChristopherNeural"
        gtts_lang = "en"

    # Tạo đường dẫn file tạm an toàn
    tmp_dir = tempfile.gettempdir()
    path = os.path.join(tmp_dir, f"zero_tts_{uuid.uuid4().hex}.mp3")
    print(f"[TTS/edge] Output path mong muốn={path}")

    # 🔥 BƯỚC 2: CỐ GẮNG CHẠY EDGE-TTS (MICROSOFT)
    try:
        print(f"[TTS/edge] Thử kết nối Microsoft Edge với voice={edge_voice}...")
        communicate = edge_tts.Communicate(text_str, edge_voice)
        await communicate.save(path)
        
        # Kiểm tra nếu file tạo ra hợp lệ từ Edge TTS
        if os.path.isfile(path) and os.path.getsize(path) >= 64:
            print(f"[TTS/edge] ✅ Thành công bằng Edge TTS! Size={os.path.getsize(path)} bytes")
            return os.path.abspath(path)
            
    except Exception as e:
        print(f"=== ⚠️ Edge TTS gặp sự cố/bị chặn server: {str(e)} ===")
        logger.warning("Edge TTS failed, chuẩn bị kích hoạt luồng cứu hộ gTTS...")

    # 🔥 BƯỚC 3: LUỒNG CỨU HỘ - CHUYỂN SANG gTTS (GOOGLE) KHI EDGE SẬP
    print(f"[TTS/Google] 🚨 KÍCH HOẠT LUỒNG CỨU HỘ GOOGLE TTS...")
    try:
        # Đảm bảo dọn dẹp file lỗi cũ nếu có trước khi ghi đè
        if os.path.isfile(path):
            try: os.remove(path)
            except: pass

        # Gọi API của Google TTS (Sử dụng HTTPS cực kỳ ổn định, chống chặn IP)
        tts = gTTS(text=text_str, lang=gtts_lang, slow=False)
        tts.save(path)
        
        if os.path.isfile(path) and os.path.getsize(path) >= 64:
            print(f"[TTS/Google] 🌟 Cứu hộ thành công bằng Google TTS! Size={os.path.getsize(path)} bytes")
            return os.path.abspath(path)
            
    except Exception as ge:
        print(f"=== ❌ Cả 2 hệ thống TTS đều thất bại: {str(ge)} ===")
        logger.exception("Cứu hộ Google TTS cũng thất bại: %s", ge)

    # 🔥 BƯỚC 4: BẪY LỖI TUYỆT ĐỐI - CHỐNG crash GIAO DIỆN STREAMLIT
    # Thay vì 'raise err' làm mất nút/mất chữ của bro, ta dọn dẹp và trả về None an toàn
    if os.path.isfile(path):
        try: os.remove(path)
        except: pass
        
    print("[TTS] 🛡️ Đã bọc lỗi thành công. Trả về None để giữ vững giao diện UI.")
    return None