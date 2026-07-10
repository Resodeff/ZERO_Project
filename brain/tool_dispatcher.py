from brain.tools import weather_search, search_internet
from brain.memory import search_documents
from brain.chat_history import get_recent_chat_block

WEATHER_KEYWORDS = ["thời tiết", "nhiệt độ", "mưa", "nắng", "weather"]

MEMORY_DOC_KEYWORDS = [
    "trong file", "trong tài liệu", "tài liệu vừa", "file vừa",
    "file tôi gửi", "file tôi vừa", "tóm tắt file", "tóm tắt tài liệu",
    "nội dung file", "nội dung tài liệu", "vừa học", "vừa upload",
    "vừa nộp", "tài liệu đó", "file đó",
]

def is_weather_query(user_input: str) -> bool:
    text = user_input.lower()
    return any(kw in text for kw in WEATHER_KEYWORDS)

def is_document_query(user_input: str) -> bool:
    """Kiểm tra nhanh bằng keyword trước khi tin vào intent MEMORY từ LLM router."""
    text = user_input.lower()
    return any(kw in text for kw in MEMORY_DOC_KEYWORDS)

def dispatch_web_search(user_input: str) -> tuple[str, str]:
    """
    Trả về (context_str, source_note) cho nhánh intent == WEB.
    Ưu tiên weather_search nếu câu hỏi có từ khóa thời tiết,
    mặc định fallback sang search_internet cho mọi trường hợp còn lại.
    """
    try:
        if is_weather_query(user_input):
            result = weather_search(user_input)
            return result, "\n\n(Tìm thấy từ dự báo thời tiết)"

        result = search_internet.invoke(user_input)
        return result, "\n\n(Tìm thấy từ Internet)"
    except Exception as e:
        return f"Lỗi khi tìm kiếm: {e}", ""

def dispatch_memory_search(vector_db, user_input: str) -> tuple[str, str]:
    """Trả về (context_str, source_note) cho nhánh intent == MEMORY."""
    try:
        past_docs = search_documents(vector_db, user_input)
    except Exception as e:
        return f"Lỗi khi tra cứu tài liệu: {e}", ""

    chat_block = get_recent_chat_block()

    parts = []
    if past_docs:
        parts.append("[Tài liệu đã học]\n" + "\n\n".join(past_docs))
    if chat_block.strip():
        parts.append("[Hội thoại gần đây]\n" + chat_block)

    if parts:
        context_str = "\n\n---\n\n".join(parts)
        source_note = "\n\n(Trích xuất từ tài liệu và/hoặc hội thoại gần đây)"
    else:
        context_str = "Không tìm thấy trong bộ nhớ tài liệu hoặc lịch sử chat gần đây."
        source_note = ""

    return context_str, source_note

def dispatch_chat_context() -> tuple[str, str]:
    """Trả về (context_str, source_note) cho nhánh trò chuyện thông thường."""
    chat_block = get_recent_chat_block()
    if chat_block.strip():
        context_str = f"[Lịch sử cuộc hội thoại vừa diễn ra]:\n{chat_block}"
    else:
        context_str = "Đây là lượt trò chuyện đầu tiên. Hãy chào hỏi người dùng."
    return context_str, ""