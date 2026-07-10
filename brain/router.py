import ollama
from brain.model_config import get_chat_model_id

def classify_intent(prompt):

    prompt_lower = prompt.lower()

    action_keywords = [
        "chụp màn hình", "screenshot", "sreen",
        "mấy giờ", "thời gian", "time",
        "âm lượng", "volume",
        "mở nhạc", "nghe nhạc", "play music",
        "tắt máy", "shutdown",
        "khởi động lại", "restart",
        "hủy", "dừng lại", "abort",
        "mở ứng dụng", "open app",
        "youtube"
    ]

    memory_keywords = [
        "trong file", "tài liệu vừa", "file vừa nạp", "file tôi gửi",
        "tóm tắt file", "tóm tắt tài liệu", "nội dung file", "nội dung tài liệu",
        "vừa học", "vừa upload", "vừa nộp", "bức ảnh đó", "ảnh vừa gửi", "ảnh tôi vừa gửi",
        "hãy nhớ", "lưu lại", "ghi nhớ", "nhớ giúp"
    ]

    for word in action_keywords:
        if word in prompt_lower:
            print(f"tìm thấy từ khóa '{word}' -> ACTION")
            return "ACTION"

    for word in memory_keywords:
        if word in prompt_lower:
            print(f"tìm thấy từ khóa '{word}' -> MEMORY")
            return "MEMORY"

    system_prompt = """
    You are an advanced Intent Classification Router for the ZERO AI project.
    Your sole task is to analyze the user's input and classify its primary intent into one of the three categories below.
    
    CLASSIFICATION CATEGORIES:
    1. "WEB": Used when the user asks for real-time information, weather updates, general knowledge, financial data (gold prices, stock market, currency rates), or anything requiring an internet search.
    2. "MEMORY": Used in the following specific scenarios:
    - The user asks about themselves (e.g., "tôi tên là gì", "tôi là ai", "nhà tôi ở đâu", "bạn nhớ gì về tôi").
    - The user refers to previous conversations or past events (e.g., "hôm qua tôi nói gì", "chúng ta đã bàn về cái gì").
    - The user explicitly commands you to remember something (e.g., "hãy nhớ tên tôi là...", "lưu lại thông tin này nhé").
    - The user asks about the content of a document, file, or PDF they previously uploaded/taught to the assistant (e.g., "trong file đó có gì", "tài liệu vừa nạp nói về cái gì", "tóm tắt file tôi vừa gửi", "nội dung tài liệu là gì").
    3. "CHAT": Used for casual conversations, emotional bonding, greeting, chitchat, coding requests, philosophical discussions, or general logic that does not require external data or memory retrieval.

    OUTPUT FORMAT:
    You MUST respond ONLY with a valid JSON object. Do not include any conversational text, markdown formatting, or explanations outside the JSON.
    Strict JSON Schema:
    {"type": "WEB"} or {"type": "MEMORY"} or {"type": "CHAT"}
    """
    try:
        response = ollama.chat(
            model=get_chat_model_id(),
            messages=[
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': prompt}
            ]
        )

        decision = response['message']['content'].strip().upper()
        decision = decision.replace(".", "").replace('"', "").strip()
        print(f"Router quyết định: {decision}")

        if "WEB" in decision:
            return "WEB"
        elif "MEMORY" in decision:
            return "MEMORY"
        else:
            return "CHAT"

    except Exception as e:
        print(f"Lỗi Router: {e}")
        return "CHAT"