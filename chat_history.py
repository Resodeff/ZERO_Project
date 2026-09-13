import sqlite3
import time
from pathlib import Path
from typing import Any, List, Optional

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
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

def append_chat_exchange(user_text: str, assistant_text: str, image_b64: Optional[str] = None, assistant_image_path: Optional[str] = None) -> None:
	"""Ghi một lượt user + assistant, sau đó cắt bớt tin cũ nhất nếu vượt cap.
	image_b64: ảnh (nếu có) gắn với lượt hỏi của user.
	assistant_image_path: đường dẫn ảnh (nếu có) Aley đính kèm khi trả lời
	(vd: lấy từ album ảnh của 1 người) — để khi F5/load lại trang, ảnh vẫn
	hiển thị đúng thay vì chỉ còn lại phần chữ.
	"""
	_DATA_DIR.mkdir(parents=True, exist_ok=True)
	now = time.time()
	conn = sqlite3.connect(str(CHAT_DB_PATH))
	try:
		_ensure_schema(conn)
		conn.execute(
			"INSERT INTO messages (role, content, ts, image_b64) VALUES (?, ?, ?, ?)",
			("user", user_text, now, image_b64),
		)
		conn.execute(
			"INSERT INTO messages (role, content, ts, image_b64, assistant_image_path) VALUES (?, ?, ?, ?, ?)",
			("assistant", assistant_text, now, None, assistant_image_path),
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
		if assistant_image_path:
			msg["image_path"] = assistant_image_path
		messages.append(msg)
	return messages

def clear_assistant_image_path(file_path: str) -> int:
	"""Xóa THAM CHIẾU (không xóa cả dòng tin nhắn/nội dung chữ) tới 1 file
	ảnh cụ thể — gọi hàm này ngay sau khi 1 ảnh bị xóa khỏi album (Management
	Panel hoặc tự động do cap), để lịch sử chat không còn hiện mãi dòng cảnh
	báo "⚠️ Ảnh đã bị xóa" cho những tin nhắn cũ. Trả về số dòng đã cập nhật."""
	if not CHAT_DB_PATH.exists():
		return 0
	conn = sqlite3.connect(str(CHAT_DB_PATH))
	try:
		_ensure_schema(conn)
		cur = conn.execute(
			"UPDATE messages SET assistant_image_path = NULL WHERE assistant_image_path = ?",
			(file_path,),
		)
		conn.commit()
		return cur.rowcount
	finally:
		conn.close()
