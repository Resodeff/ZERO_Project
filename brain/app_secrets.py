"""Đọc biến môi trường nhạy cảm từ .env (thư mục gốc dự án)."""
import os
from pathlib import Path
from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(_ROOT / ".env")

def require_app_password() -> str:
	"""Mật khẩu UI; bắt buộc có trong .env (không hardcode trong code)."""
	pw = os.getenv("ZERO_APP_PASSWORD", "").strip()
	if not pw:
		raise RuntimeError(
			"Thiếu **ZERO_APP_PASSWORD** trong file `.env`. "
			"Hãy sao chép `.env.example` thành `.env`, đặt mật khẩu rồi khởi động lại ứng dụng."
		)
	return pw
