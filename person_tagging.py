import re

# Các mẫu câu tag ảnh phổ biến. Thêm mẫu mới vào đây nếu người dùng hay
# nói kiểu khác mà không được nhận diện.
_TAG_PATTERNS = [
    re.compile(r"đây là (?:ảnh|hình)(?: của)?\s+(.+)", re.IGNORECASE),
    re.compile(r"(?:ảnh|hình) này là(?: của)?\s+(.+)", re.IGNORECASE),
    re.compile(r"(?:ảnh|hình) của\s+(.+)", re.IGNORECASE),
]

def detect_photo_tag(user_input: str) -> str | None:
    """
    Trả về tên người nếu user_input khớp mẫu tag ảnh rõ ràng (vd: "đây là ảnh
    của ABC"), ngược lại trả về None. Chỉ nhận diện tag TƯỜNG MINH theo yêu
    cầu thiết kế — không tự đoán/suy luận tên người từ ảnh.
    """
    if not user_input:
        return None
    text = user_input.strip()
    for pattern in _TAG_PATTERNS:
        match = pattern.search(text)
        if match:
            name = match.group(1).strip(" .!?,;:\n")
            if name:
                return name
    return None