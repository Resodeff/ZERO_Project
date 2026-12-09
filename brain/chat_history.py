import sqlite3
import time
import os
import json
from pathlib import Path
from typing import Any, List, Optional

# Cho phép test override qua biến môi trường ZERO_DATA_DIR để KHÔNG đụng vào
# dữ liệu thật khi chạy Playwright test (mặc định vẫn như cũ nếu không set).
_DATA_DIR = Path(os.getenv("ZERO_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
CHAT_DB_PATH = _DATA_DIR / "chat_history.sqlite3"

# Tổng số dòng tin nhắn (user + assistant) tối đa trong DB
MAX_STORED_MESSAGES = 30
# Số tin gần nhất đưa vào ngữ cảnh khi intent MEMORY (hội thoại)
RECENT_MESSAGES_FOR_MEMORY = 20
# Streamlit: giữ tối đa bao nhiêu tin trên UI (kể cả lời chào đầu)
MAX_UI_MESSAGES = 34

def _ensure_schema(conn: sqlite3.Connection) -> None:
	conn.execute(
		"""
		CREATE TABLE IF NOT EXISTS messages (
			id INTEGER PRIMARY KEY AUTOINCREMENT,
			role TEXT NOT NULL,
			content TEXT NOT NULL,
			ts REAL NOT NULL
		)
		"""
	)

	existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(messages)").fetchall()}
	if "image_b64" not in existing_cols:
		conn.execute("ALTER TABLE messages ADD COLUMN image_b64 TEXT")
		conn.commit()
	if "assistant_image_path" not in existing_cols:
		conn.execute("ALTER TABLE messages ADD COLUMN assistant_image_path TEXT")
		conn.commit()

def _trim_to_cap(conn: sqlite3.Connection, cap: int) -> None:
	row = conn.execute("SELECT COUNT(*) FROM messages").fetchone()
	n = row[0] if row else 0
	if n <= cap:
		return
	to_drop = n - cap
	conn.execute(
		"""
		DELETE FROM messages WHERE id IN (
			SELECT id FROM messages ORDER BY id ASC LIMIT ?
		)
		""",
		(to_drop,),
	)
	conn.commit()

def append_chat_exchange(user_text: str, assistant_text: str, image_b64: Optional[str] = None, assistant_image_paths: Optional[List[str]] = None) -> None:
	"""Ghi một lượt user + assistant, sau đó cắt bớt tin cũ nhất nếu vượt cap.
	image_b64: ảnh (nếu có) gắn với lượt hỏi của user.
	assistant_image_paths: DANH SÁCH đường dẫn ảnh (nếu có) Aley đính kèm khi
	trả lời (vd: cả album của 1 người, không chỉ 1 ảnh) — lưu dạng JSON trong
	cùng cột assistant_image_path cũ. Để khi F5/load lại trang, ảnh vẫn hiển
	thị đúng thay vì chỉ còn lại phần chữ.
	"""
	_DATA_DIR.mkdir(parents=True, exist_ok=True)
	now = time.time()
	encoded_paths = json.dumps(assistant_image_paths) if assistant_image_paths else None
	conn = sqlite3.connect(str(CHAT_DB_PATH))
	try:
		_ensure_schema(conn)
		conn.execute(
			"INSERT INTO messages (role, content, ts, image_b64) VALUES (?, ?, ?, ?)",
			("user", user_text, now, image_b64),
		)
		conn.execute(
			"INSERT INTO messages (role, content, ts, image_b64, assistant_image_path) VALUES (?, ?, ?, ?, ?)",
			("assistant", assistant_text, now, None, encoded_paths),
		)
		conn.commit()
		_trim_to_cap(conn, MAX_STORED_MESSAGES)
	finally:
		conn.close()

def get_recent_chat_block(limit: Optional[int] = None) -> str:
	"""Khối text hội thoại gần đây (cho MEMORY / ngữ cảnh), không embedding."""
	lim = RECENT_MESSAGES_FOR_MEMORY if limit is None else limit
	if not CHAT_DB_PATH.exists():
		return ""
	conn = sqlite3.connect(str(CHAT_DB_PATH))
	try:
		_ensure_schema(conn)
		rows = conn.execute(
			"""
			SELECT role, content FROM messages
			ORDER BY id DESC LIMIT ?
			""",
			(lim,),
		).fetchall()
	finally:
		conn.close()
	rows = list(reversed(rows))
	if not rows:
		return ""
	lines = []
	for role, content in rows:
		label = "Người dùng" if role == "user" else "Aley"
		lines.append(f"{label}: {content}")
	return "\n".join(lines)

def trim_streamlit_messages(messages: List[Any]) -> List[Any]:
	"""Giữ lời chào assistant đầu tiên (nếu có) + các tin sau cùng, tối đa MAX_UI_MESSAGES."""
	if len(messages) <= MAX_UI_MESSAGES:
		return messages
	greeting = messages[0] if messages and messages[0].get("role") == "assistant" else None
	rest = messages[1:] if greeting else messages
	slots = MAX_UI_MESSAGES - 1 if greeting else MAX_UI_MESSAGES
	tail = rest[-slots:] if slots > 0 else []
	if greeting:
		return [greeting] + tail
	return list(rest[-MAX_UI_MESSAGES:])

def _parse_stored_photo_paths(raw: Optional[str]) -> List[str]:
	"""Đọc giá trị cột assistant_image_path, tương thích cả 2 định dạng:
	- Dữ liệu CŨ: 1 chuỗi đường dẫn đơn (trước khi hỗ trợ nhiều ảnh/album)
	- Dữ liệu MỚI: chuỗi JSON list nhiều đường dẫn
	Luôn trả về list (rỗng nếu raw là None/rỗng)."""
	if not raw:
		return []
	try:
		parsed = json.loads(raw)
		if isinstance(parsed, list):
			return parsed
		return [raw]
	except (json.JSONDecodeError, TypeError):
		return [raw]

#load lịch sử tin nhắn
def load_ui_messages() -> List[dict]:
	"""Lấy toàn bộ lịch sử tin nhắn từ DB để nạp vào giao diện Streamlit khi khởi động"""
	if not CHAT_DB_PATH.exists():
		return []
	conn = sqlite3.connect(str(CHAT_DB_PATH))
	try:
		_ensure_schema(conn)
		# Lấy tối đa số lượng tin nhắn hiển thị trên UI
		rows = conn.execute(
			"""
			SELECT role, content, image_b64, assistant_image_path FROM messages
			ORDER BY id DESC LIMIT ?
			""",
			(MAX_UI_MESSAGES,),
		).fetchall()
	finally:
		conn.close()

	rows = list(reversed(rows))
	messages = []
	for role, content, image_b64, assistant_image_path in rows:
		msg = {"role": role, "content": content}
		if image_b64:
			msg["image_b64"] = image_b64
		photo_paths = _parse_stored_photo_paths(assistant_image_path)
		if photo_paths:
			msg["image_paths"] = photo_paths
		messages.append(msg)
	return messages

def clear_assistant_image_path(file_path: str) -> int:
	"""Xóa THAM CHIẾU tới 1 file ảnh cụ thể khỏi lịch sử chat (không xóa cả
	dòng tin nhắn/nội dung chữ) — gọi ngay sau khi 1 ảnh bị xóa khỏi album
	(Management Panel hoặc tự động do cap). Nếu tin nhắn có NHIỀU ảnh (cả
	album), chỉ gỡ đúng ảnh vừa bị xóa, GIỮ NGUYÊN các ảnh còn lại trong
	cùng tin nhắn đó. Trả về số dòng tin nhắn bị ảnh hưởng."""
	if not CHAT_DB_PATH.exists():
		return 0
	conn = sqlite3.connect(str(CHAT_DB_PATH))
	try:
		_ensure_schema(conn)
		rows = conn.execute(
			"SELECT id, assistant_image_path FROM messages WHERE assistant_image_path IS NOT NULL"
		).fetchall()

		updated = 0
		for row_id, raw in rows:
			paths = _parse_stored_photo_paths(raw)
			if file_path not in paths:
				continue
			remaining = [p for p in paths if p != file_path]
			new_value = json.dumps(remaining) if remaining else None
			conn.execute(
				"UPDATE messages SET assistant_image_path = ? WHERE id = ?",
				(new_value, row_id),
			)
			updated += 1

		conn.commit()
		return updated
	finally:
		conn.close()