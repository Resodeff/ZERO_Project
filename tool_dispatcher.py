from brain.tools import weather_search, search_internet
from brain.memory import search_documents
from brain.memory_store import search_semantic_memories_by_similarity, get_profile, get_person_photos, find_mentioned_person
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

def dispatch_web_search(user_input: str) -> tuple[str, str, str | None]:
    """
    Trả về (context_str, source_note, photo_path) cho nhánh intent == WEB.
    Ưu tiên weather_search nếu câu hỏi có từ khóa thời tiết,
    mặc định fallback sang search_internet cho mọi trường hợp còn lại.
    """
    try:
        if is_weather_query(user_input):
            result = weather_search(user_input)
            return result, "\n\n(Tìm thấy từ dự báo thời tiết)", None

        result = search_internet.invoke(user_input)
        return result, "\n\n(Tìm thấy từ Internet)", None
    except Exception as e:
        return f"Lỗi khi tìm kiếm: {e}", "", None

def dispatch_memory_search(vector_db, user_input: str) -> tuple[str, str, str | None]:
    """Trả về (context_str, source_note, photo_path) cho nhánh intent == MEMORY."""
    try:
        past_docs = search_documents(vector_db, user_input)
    except Exception as e:
        return f"Lỗi khi tra cứu tài liệu: {e}", "", None

    semantic_memories = search_semantic_memories_by_similarity(user_input, k=5, min_confidence=0.5)
    profile_facts = get_profile()

    chat_block = get_recent_chat_block()

    photo_path = None
    mentioned_person = find_mentioned_person(user_input)
    if mentioned_person:
        photos = get_person_photos(mentioned_person, limit=1)
        if photos:
            photo_path = photos[0]["file_path"]

    parts = []
    if profile_facts:
        profile_lines = [f"- {f['key']}: {f['value']}" for f in profile_facts]
        parts.append("[Hồ sơ người dùng]\n" + "\n".join(profile_lines))
    if semantic_memories:
        semantic_lines = [f"- {m['content']}" for m in semantic_memories]
        parts.append("[Tri thức dài hạn đã tổng hợp]\n" + "\n".join(semantic_lines))
    if mentioned_person and photo_path:
        parts.append(f"[Album ảnh]\nĐã tìm thấy ảnh của {mentioned_person}, sẽ hiển thị kèm câu trả lời.")
    if past_docs:
        parts.append("[Tài liệu đã học]\n" + "\n\n".join(past_docs))
    if chat_block.strip():
        parts.append("[Hội thoại gần đây]\n" + chat_block)

    if parts:
        context_str = "\n\n---\n\n".join(parts)
        source_note = "\n\n(Trích xuất từ ký ức dài hạn, hồ sơ cá nhân, tài liệu, và/hoặc hội thoại gần đây)"
    else:
        context_str = "Không tìm thấy trong bộ nhớ tài liệu hoặc lịch sử chat gần đây."
        source_note = ""

    return context_str, source_note, photo_path

def dispatch_chat_context() -> tuple[str, str, str | None]:
    """Trả về (context_str, source_note, photo_path) cho nhánh trò chuyện thông thường."""
    chat_block = get_recent_chat_block()
    if chat_block.strip():
        context_str = f"[Lịch sử cuộc hội thoại vừa diễn ra]:\n{chat_block}"
    else:
        context_str = "Đây là lượt trò chuyện đầu tiên. Hãy chào hỏi người dùng."
    return context_str, "", None