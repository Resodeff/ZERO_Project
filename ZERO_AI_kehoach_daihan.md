# ZERO AI — Kế hoạch chuyển đổi từ Streamlit sang AI Server + Web + Mobile

> Mục tiêu: xây dựng ZERO AI thành một hệ thống AI local có thể chạy toàn bộ model nặng trên PC, đồng thời cung cấp API để Web, Android và iOS sử dụng chung một AI Core.
>
> Nguyên tắc lớn: Không viết lại ZERO từ đầu. Giữ AI Core hiện tại, tách giao diện ra khỏi logic AI, sau đó xây FastAPI làm lớp API trung gian.

---

# 1. Tầm nhìn cuối cùng

ZERO AI sẽ chuyển từ:

```text
Streamlit → AI
```

thành:

```text
                         ZERO AI SERVER
                    PC / Desktop của người dùng
                              │
                         FastAPI API
                              │
                    ┌─────────┴─────────┐
                    │      AI Core      │
                    │                   │
                    │ Brain             │
                    │ Orchestrator      │
                    │ Memory            │
                    │ RAG               │
                    │ Vision            │
                    │ TTS               │
                    └─────────┬─────────┘
                              │
             ┌────────────────┼────────────────┐
             │                │                │
          Ollama           ChromaDB         VieNeu
            LLM             Memory            TTS
             │                │                │
             └────────────────┼────────────────┘
                              │
                    ┌─────────┼─────────┐
                    │         │         │
                  Web       Android     iOS
                React/TS   Mobile App  Mobile App
```

PC chịu trách nhiệm chạy LLM, embedding, ChromaDB, Memory, Document, Image/Vision và VieNeu TTS.

Client chỉ chịu trách nhiệm giao diện, nhập text, chọn file, hiển thị kết quả, phát audio và trải nghiệm người dùng.

Điện thoại không cần tải model AI nặng.

---

# 2. Vấn đề hiện tại

ZERO đã có nhiều thành phần:

```text
Streamlit
Ollama
ChromaDB
LangChain
Memory
RAG
Document
Image
Vision
VieNeu TTS
Playwright
```

Nếu toàn bộ logic được gọi trực tiếp từ `app.py`, hệ thống sẽ bị phụ thuộc vào Streamlit.

Mục tiêu:

```text
                         ┌── Streamlit
                         │
                         ├── React Web
                         │
Client ─── API ──────────┼── Android
                         │
                         └── iOS
                              │
                           FastAPI
                              │
                           AI Core
```

---

# 3. Nguyên tắc kiến trúc

## 3.1 AI Core không phụ thuộc UI

Không nên:

```python
def process_ai_response():
    st.session_state...
    st.write(...)
    st.image(...)
```

Nên:

```python
def process_ai_response(message, context):
    ...
    return result
```

UI tự quyết định cách hiển thị `result`.

## 3.2 Client không truy cập trực tiếp model

Không nên:

```text
React → Ollama
Mobile → ChromaDB
Mobile → VieNeu
```

Nên:

```text
React ──┐
Mobile ─┼──→ FastAPI ─→ AI Core ─→ Models
iOS ────┘
```

## 3.3 API là hợp đồng giữa Client và AI

Ví dụ:

```http
POST /api/v1/chat
```

Client chỉ cần biết request/response contract, không cần biết bên trong chạy Ollama, ChromaDB hay VieNeu.

---

# 4. Công nghệ đề xuất

## Backend

```text
Python
FastAPI
Uvicorn
Pydantic
```

## AI

```text
Ollama
LangChain
ChromaDB
Ollama Embeddings
Vision model
VieNeu TTS
```

## Web

```text
React
TypeScript
Vite
```

Có thể bổ sung:

```text
Tailwind CSS
Lucide Icons
```

sau khi chức năng cơ bản ổn định.

## Testing

```text
pytest
pytest-playwright
Playwright
```

## Mobile

Chưa cần quyết định ngay. Có thể chọn Flutter hoặc React Native sau.

---

# 5. Cấu trúc thư mục mục tiêu

Không cần di chuyển tất cả ngay lập tức.

```text
ZERO_AI/
│
├── app.py
│
├── api/
│   ├── __init__.py
│   ├── main.py
│   ├── routes/
│   │   ├── __init__.py
│   │   ├── health.py
│   │   ├── chat.py
│   │   ├── conversations.py
│   │   ├── memory.py
│   │   ├── upload.py
│   │   ├── vision.py
│   │   └── tts.py
│   └── schemas/
│       ├── __init__.py
│       ├── chat.py
│       ├── conversation.py
│       ├── memory.py
│       ├── upload.py
│       └── tts.py
│
├── brain/
├── orchestrator/
├── memory/
├── vision/
├── tts/
├── data/
├── data_test/
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── e2e/
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── hooks/
│   │   ├── services/
│   │   ├── stores/
│   │   └── types/
│   ├── package.json
│   └── vite.config.ts
│
├── requirements.txt
├── pytest.ini
├── .env
└── README.md
```

---

# 6. Giai đoạn 0 — Đóng băng hệ thống hiện tại

## Mục tiêu

Trước khi refactor phải có một mốc ổn định.

Checklist:

- [ ] Streamlit chạy.
- [ ] Ollama chạy.
- [ ] ChromaDB hoạt động.
- [ ] Chat hoạt động.
- [ ] Memory hoạt động.
- [ ] Document hoạt động.
- [ ] Image hoạt động.
- [ ] Vision hoạt động.
- [ ] VieNeu TTS hoạt động.
- [ ] Unit test hoạt động.
- [ ] E2E test hoạt động.
- [ ] Test database không dùng nhầm production database.

Không thêm tính năng mới nếu không cần thiết ở giai đoạn này.

---

# 7. Giai đoạn 1 — Tách AI Core khỏi Streamlit

Đây là giai đoạn quan trọng nhất.

Hiện tại có thể đang là:

```text
app.py
  ↓
Streamlit
  ↓
process_ai_response()
  ↓
brain/orchestrator/memory
```

Mục tiêu:

```text
app.py
  ↓
AI Core

FastAPI
  ↓
AI Core
```

Cả hai dùng chung logic.

AI Core không được gọi trực tiếp:

```python
st.write()
st.error()
st.image()
st.audio()
st.session_state
```

Thay vào đó có thể trả:

```python
return {
    "text": "...",
    "images": [],
    "documents": [],
    "audio": None,
    "metadata": {}
}
```

---

# 8. Giai đoạn 2 — Tạo FastAPI

Cài trong `venv`:

```bat
venv\Scripts\activate
python -m pip install fastapi uvicorn python-multipart
```

Tạo:

```text
api/main.py
```

Nội dung tối thiểu:

```python
from fastapi import FastAPI

app = FastAPI(
    title="ZERO AI API",
    version="1.0.0"
)

@app.get("/api/v1/health")
def health():
    return {
        "status": "ok",
        "service": "ZERO AI"
    }
```

Chạy:

```bat
python -m uvicorn api.main:app --reload
```

API:

```text
http://127.0.0.1:8000
```

Swagger:

```text
http://127.0.0.1:8000/docs
```

---

# 9. Giai đoạn 3 — Health Check

Endpoint:

```http
GET /api/v1/health
```

Response:

```json
{
    "status": "ok",
    "service": "ZERO AI"
}
```

Sau này có thể mở rộng:

```json
{
    "status": "ok",
    "service": "ZERO AI",
    "ollama": true,
    "chromadb": true,
    "tts": true
}
```

Nhưng ban đầu chỉ cần kiểm tra FastAPI.

---

# 10. Giai đoạn 4 — Chat API

Endpoint:

```http
POST /api/v1/chat
```

Request:

```json
{
    "message": "Xin chào Aley",
    "conversation_id": "abc123"
}
```

Backend:

```text
POST /chat
    ↓
Validate request
    ↓
Orchestrator
    ↓
Memory
    ↓
RAG
    ↓
Ollama
    ↓
Response
```

Response:

```json
{
    "conversation_id": "abc123",
    "message": "Xin chào! Tôi đây."
}
```

Schema:

```python
from pydantic import BaseModel

class ChatRequest(BaseModel):
    message: str
    conversation_id: str | None = None

class ChatResponse(BaseModel):
    conversation_id: str
    message: str
```

---

# 11. Giai đoạn 5 — Streaming AI

Sau khi `/chat` bình thường hoạt động, làm streaming.

Mục tiêu:

```text
Xin
Xin chào
Xin chào bạn
Xin chào bạn, tôi...
```

Công nghệ đề xuất ban đầu:

```text
SSE — Server-Sent Events
```

Sau này nếu cần realtime hai chiều mạnh hơn:

```text
WebSocket
```

Không cần dùng WebSocket ngay từ đầu.

---

# 12. Giai đoạn 6 — Conversation API

API:

```http
POST   /api/v1/conversations
GET    /api/v1/conversations
GET    /api/v1/conversations/{id}
DELETE /api/v1/conversations/{id}
```

Ví dụ:

```json
{
    "id": "abc123",
    "title": "Học C++",
    "created_at": "...",
    "updated_at": "..."
}
```

Mục tiêu UI:

```text
+ New Chat
Chat 01
Chat 02
Chat 03
```

---

# 13. Giai đoạn 7 — Memory API

API:

```http
GET    /api/v1/memory
POST   /api/v1/memory
PATCH  /api/v1/memory/{id}
DELETE /api/v1/memory/{id}
```

Memory phải được xử lý theo ngữ nghĩa.

Ví dụ câu:

```text
"Đây là vợ tôi"
```

nên được chuẩn hóa thành quan hệ:

```text
subject = user
relation = spouse
object = person
```

thay vì lưu một đoạn text dễ khiến LLM suy diễn sai đại từ hoặc vai trò.

---

# 14. Giai đoạn 8 — Document API

Endpoint:

```http
POST /api/v1/upload/document
```

Flow:

```text
Client
  ↓
DOCX/PDF/TXT
  ↓
FastAPI
  ↓
Document parser
  ↓
Text extraction
  ↓
Chunking
  ↓
Embedding
  ↓
ChromaDB
```

Client không cần biết ChromaDB tồn tại.

---

# 15. Giai đoạn 9 — Image/Vision API

Endpoints:

```http
POST /api/v1/upload/image
POST /api/v1/vision
```

Flow:

```text
Image
  ↓
FastAPI
  ↓
Vision model
  ↓
AI processing
  ↓
Response
```

Có thể hỗ trợ:

- mô tả ảnh;
- hỏi đáp về ảnh;
- phân tích ảnh;
- đưa ảnh vào conversation;
- lưu thông tin cần thiết vào memory khi người dùng yêu cầu.

---

# 16. Giai đoạn 10 — TTS API

Endpoint:

```http
POST /api/v1/tts
```

Request:

```json
{
    "text": "Xin chào, tôi là Aley"
}
```

Backend:

```text
FastAPI
   ↓
VieNeu
   ↓
Audio
```

Response có thể là file:

```text
audio/wav
```

hoặc URL tới file audio.

Mobile không cần cài VieNeu.

---

# 17. Giai đoạn 11 — React + TypeScript

Sau khi API cơ bản ổn định:

```bash
npm create vite@latest frontend -- --template react-ts
cd frontend
npm install
npm run dev
```

UI đầu tiên:

```text
┌─────────────────────────────────────────────┐
│ ZERO AI                              ⚙      │
├──────────────┬──────────────────────────────┤
│              │          Aley                │
│ + New Chat   │                              │
│              │ User                         │
│ Chat 01      │ Xin chào                     │
│ Chat 02      │                              │
│ Chat 03      │ Aley                         │
│              │ Xin chào!                    │
│ Memory       │                              │
│ Documents    ├──────────────────────────────┤
│              │ 📎 Message...             ➤ │
└──────────────┴──────────────────────────────┘
```

Milestone đầu:

- [ ] Chat;
- [ ] New Chat;
- [ ] Conversation list;
- [ ] Streaming;
- [ ] Error handling.

---

# 18. Giai đoạn 12 — File Upload trên Web

Frontend gửi:

```text
multipart/form-data
```

Backend nhận:

```python
UploadFile
```

Phân loại:

```text
image/* → Vision
.pdf     → Document
.docx    → Document
.txt     → Document
```

Backend là nơi quyết định pipeline xử lý.

---

# 19. Giai đoạn 13 — Memory Panel

React gọi:

```http
GET /api/v1/memory
```

Hiển thị:

```text
MEMORY

Long-term
├── ...
├── ...
└── ...

Semantic
├── ...
└── ...

Recent
├── ...
└── ...
```

Cho phép xem/xóa/chỉnh sửa tùy thiết kế.

---

# 20. Giai đoạn 14 — Authentication

Trước khi mở API ra Internet phải có authentication.

Flow:

```text
Client
  ↓
POST /auth/login
  ↓
FastAPI
  ↓
Access Token
```

Request:

```http
Authorization: Bearer <token>
```

Không có token:

```text
401 Unauthorized
```

Không nên mở API AI ra Internet mà không có xác thực.

---

# 21. Giai đoạn 15 — PC trở thành AI Server

PC có thể chạy:

```text
PC
│
├── FastAPI :8000
├── Ollama :11434
├── ChromaDB
├── VieNeu
├── Vision
└── ZERO AI Core
```

Client chỉ truy cập FastAPI.

Không expose trực tiếp:

```text
Ollama
ChromaDB
Model files
VieNeu internals
```

---

# 22. Giai đoạn 16 — Local Network

Trước Internet, test LAN:

```text
PC
192.168.1.100
     │
     │ Wi-Fi
     │
Android
```

Android gọi:

```text
http://192.168.1.100:8000/api/v1/chat
```

Mục tiêu:

```text
Phone
 ↓
Wi-Fi
 ↓
PC
 ↓
FastAPI
 ↓
Ollama
 ↓
Response
```

---

# 23. Giai đoạn 17 — Remote Internet

Chỉ làm sau khi LAN ổn.

Kiến trúc:

```text
Mobile
   ↓
HTTPS
   ↓
Reverse Proxy / Tunnel
   ↓
FastAPI
   ↓
ZERO
```

Cần:

- HTTPS;
- authentication;
- firewall;
- rate limiting;
- log;
- giới hạn upload;
- timeout;
- kiểm soát file.

Không mở trực tiếp service nội bộ ra Internet.

---

# 24. Giai đoạn 18 — Mobile

Mobile chỉ cần:

```text
UI
API Client
Authentication
Local cache
Audio player
File picker
```

Không cần model AI nặng.

Flow:

```text
📱 Mobile
   │
   ├── Login
   ├── Chat
   ├── Conversations
   ├── Memory
   ├── Upload
   ├── Vision
   └── TTS
          │
          ▼
      ZERO API
          │
          ▼
       PC Server
```

---

# 25. Vì sao Mobile không cần model?

Ví dụ server có:

```text
LLM       = vài GB
Vision    = vài GB
Embedding = vài trăm MB
TTS       = nhiều GB
```

Mobile chỉ gửi:

```json
{
    "message": "Xin chào"
}
```

Server xử lý:

```text
Ollama
Chroma
Memory
VieNeu
```

Sau đó trả kết quả.

Điện thoại chỉ hiển thị.

---

# 26. Offline

Nếu PC tắt:

```text
Mobile
 ↓
ZERO API
 ↓
PC OFF
 ↓
Không dùng được AI local
```

Đây là đặc điểm bình thường của mô hình PC làm AI server.

Nếu sau này muốn dùng mọi lúc có thể đưa backend/model lên server riêng hoặc cloud GPU.

---

# 27. Testing Architecture

```text
tests/
│
├── unit/
├── integration/
└── e2e/
```

## Unit

Test:

- memory parser;
- relationship parser;
- helper;
- text processing;
- schema.

Không cần model.

## Integration

Test:

```text
FastAPI
+
Ollama
+
ChromaDB
```

## E2E

Test:

```text
Browser
 ↓
React
 ↓
FastAPI
 ↓
AI
```

---

# 28. Timeout

ZERO chạy model local nên không được giả định mọi request hoàn thành trong vài giây.

Các bài test AI có thể cần:

```python
timeout=30 * 60 * 1000
```

tức 30 phút.

Đặc biệt:

- Vision;
- Document;
- TTS;
- E2E chat.

---

# 29. Delay giữa các test

Nếu model local cần thời gian nghỉ:

```python
import time

time.sleep(5)
```

Tốt hơn là quản lý delay bằng fixture để không phải copy vào từng test.

---

# 30. Environment

ZERO cần Python environment riêng:

```text
ZERO_AI/
└── venv/
```

Kiểm tra:

```bat
where python
```

phải trỏ tới:

```text
D:\ZERO_Project\ZERO_AI\venv\Scripts\python.exe
```

Khi cài package:

```bat
python -m pip install ...
```

để tránh cài nhầm vào Python global.

---

# 31. Requirements

`requirements.txt` chứa dependency của ZERO.

Sau khi môi trường ổn định có thể tạo lock file:

```bat
python -m pip freeze > requirements-lock.txt
```

Không tự ý nâng toàn bộ package nếu hệ thống đang ổn định.

---

# 32. Environment variables

Ví dụ `.env`:

```env
OLLAMA_HOST=http://127.0.0.1:11434

CHROMA_DB_PATH=./data/chroma_db

ZERO_API_HOST=0.0.0.0
ZERO_API_PORT=8000

TTS_BACKEND=onnx
TTS_PRECISION=fp32
```

Không commit secret vào Git.

---

# 33. API versioning

Ngay từ đầu:

```text
/api/v1/
```

Ví dụ:

```text
/api/v1/chat
/api/v1/memory
/api/v1/upload
```

Sau này nếu cần thay đổi breaking API:

```text
/api/v2/
```

Client cũ vẫn có thể dùng v1.

---

# 34. API dự kiến

## System

```http
GET /api/v1/health
GET /api/v1/status
```

## Authentication

```http
POST /api/v1/auth/login
POST /api/v1/auth/logout
```

## Chat

```http
POST /api/v1/chat
POST /api/v1/chat/stream
```

## Conversation

```http
POST   /api/v1/conversations
GET    /api/v1/conversations
GET    /api/v1/conversations/{id}
DELETE /api/v1/conversations/{id}
```

## Memory

```http
GET    /api/v1/memory
POST   /api/v1/memory
PATCH  /api/v1/memory/{id}
DELETE /api/v1/memory/{id}
```

## File

```http
POST /api/v1/upload/document
POST /api/v1/upload/image
```

## Vision

```http
POST /api/v1/vision
```

## TTS

```http
POST /api/v1/tts
```

---

# 35. Error Handling

Không trả traceback Python trực tiếp cho client.

Không nên:

```json
{
    "error": "Traceback..."
}
```

Nên:

```json
{
    "error": {
        "code": "MODEL_TIMEOUT",
        "message": "AI model took too long to respond."
    }
}
```

Các mã lỗi dự kiến:

```text
MODEL_UNAVAILABLE
MODEL_TIMEOUT
OLLAMA_OFFLINE
CHROMA_UNAVAILABLE
INVALID_FILE
FILE_TOO_LARGE
UNAUTHORIZED
NOT_FOUND
```

---

# 36. Logging

Backend nên có log:

```text
[API]
[CHAT]
[MEMORY]
[RAG]
[VISION]
[TTS]
[UPLOAD]
[ERROR]
```

Ví dụ:

```text
[CHAT] conversation=abc123
[CHAT] model started
[CHAT] model completed in 32.4s
[TTS] generated in 8.2s
```

Điều này rất quan trọng khi debug model local.

---

# 37. Performance

Không tối ưu quá sớm.

Thứ tự:

```text
Correctness
↓
Architecture
↓
Testing
↓
Performance
```

Sau khi hoạt động mới xem:

- caching;
- model loading;
- concurrent requests;
- queue;
- GPU;
- batching;
- streaming.

---

# 38. Nhiều request cùng lúc

PC local có thể không đủ sức xử lý đồng thời:

```text
Mobile 1 → LLM
Mobile 2 → LLM
Mobile 3 → Vision
```

Về sau có thể dùng:

```text
Request
 ↓
Queue
 ↓
AI Worker
 ↓
Model
```

Nhưng chưa cần queue ở giai đoạn đầu.

---

# 39. Security

Khi chỉ chạy localhost:

```text
127.0.0.1
```

rủi ro thấp hơn.

Khi LAN:

```text
192.168.x.x
```

cần kiểm soát firewall.

Khi Internet phải quan tâm:

- authentication;
- HTTPS;
- rate limit;
- file validation;
- file size limit;
- path traversal;
- CORS;
- secret management;
- logging.

Không lưu file upload tùy ý mà không kiểm tra đường dẫn và loại file.

---

# 40. CORS

Trong development:

```text
React:
http://localhost:5173

FastAPI:
http://localhost:8000
```

là hai origin khác nhau.

Có thể cấu hình:

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173"
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

Production phải giới hạn origin cụ thể.

---

# 41. Streamlit sẽ đi đâu?

Không xóa ngay.

Trong quá trình chuyển đổi:

```text
Streamlit ───→ AI Core
React ────────→ FastAPI ───→ AI Core
```

Sau khi React hoàn chỉnh:

```text
React ────────→ FastAPI ───→ AI Core
```

Streamlit có thể:

- bỏ;
- hoặc giữ làm developer/admin interface.

---

# 42. Milestone 1 — Backend Skeleton

- [ ] FastAPI cài thành công.
- [ ] `/health`.
- [ ] Swagger hoạt động.
- [ ] Uvicorn chạy.
- [ ] Streamlit vẫn hoạt động.

---

# 43. Milestone 2 — Chat API

- [ ] `/chat`.
- [ ] gọi được AI Core.
- [ ] Ollama hoạt động.
- [ ] response JSON.
- [ ] error handling.

---

# 44. Milestone 3 — Streaming

- [ ] SSE.
- [ ] stream token.
- [ ] frontend test được.
- [ ] timeout hợp lý.

---

# 45. Milestone 4 — Conversation

- [ ] tạo chat.
- [ ] lấy danh sách chat.
- [ ] lấy lịch sử.
- [ ] xóa chat.

---

# 46. Milestone 5 — Memory

- [ ] GET memory.
- [ ] ADD memory.
- [ ] DELETE memory.
- [ ] relationship representation.
- [ ] không suy diễn sai đại từ/quan hệ.

---

# 47. Milestone 6 — Files

- [ ] DOCX.
- [ ] PDF.
- [ ] TXT.
- [ ] Image.
- [ ] random test files.
- [ ] upload validation.

---

# 48. Milestone 7 — Vision

- [ ] upload image.
- [ ] gửi prompt kèm image.
- [ ] đợi model hoàn thành.
- [ ] trả kết quả.
- [ ] E2E test.

---

# 49. Milestone 8 — TTS

- [ ] VieNeu CPU.
- [ ] `/tts`.
- [ ] trả audio.
- [ ] test audio.
- [ ] cache nếu cần.

---

# 50. Milestone 9 — React Web

- [ ] React + TypeScript.
- [ ] Chat UI.
- [ ] streaming.
- [ ] conversation.
- [ ] upload.
- [ ] memory panel.

---

# 51. Milestone 10 — Authentication

- [ ] login.
- [ ] token.
- [ ] protected routes.
- [ ] logout.
- [ ] session handling.

---

# 52. Milestone 11 — LAN Mobile Test

- [ ] PC server.
- [ ] điện thoại cùng Wi-Fi.
- [ ] gọi `/health`.
- [ ] gọi `/chat`.
- [ ] upload image.
- [ ] TTS.

---

# 53. Milestone 12 — Mobile

- [ ] UI.
- [ ] API client.
- [ ] login.
- [ ] chat.
- [ ] streaming.
- [ ] file.
- [ ] memory.
- [ ] TTS.
- [ ] Vision.

---

# 54. Thứ tự ưu tiên tuyệt đối

```text
1. Ổn định ZERO hiện tại
        ↓
2. Tách AI Core
        ↓
3. FastAPI
        ↓
4. /health
        ↓
5. /chat
        ↓
6. Streaming
        ↓
7. Conversation
        ↓
8. Memory
        ↓
9. Document
        ↓
10. Vision
        ↓
11. TTS
        ↓
12. React Web
        ↓
13. Authentication
        ↓
14. LAN
        ↓
15. Mobile
        ↓
16. Internet
```

Không nên đảo thành:

```text
React
 ↓
Mobile
 ↓
API
 ↓
AI
```

vì rất dễ phải viết lại.

---

# 55. Tiêu chí hoàn thành ZERO Server

```text
[✓] FastAPI chạy
[✓] Health check
[✓] Chat API
[✓] Streaming
[✓] Conversation
[✓] Memory
[✓] RAG
[✓] Document
[✓] Vision
[✓] TTS
[✓] Authentication
[✓] Logging
[✓] Error handling
[✓] Tests
```

Khi đạt đây:

```text
React
Android
iOS
```

đều chỉ cần làm client.

---

# 56. Tiêu chí hoàn thành Web

```text
[ ] Chat
[ ] Streaming
[ ] Conversation
[ ] Upload
[ ] Document
[ ] Image
[ ] Memory
[ ] TTS
[ ] Vision
[ ] Settings
[ ] Authentication
```

Web không chứa model.

---

# 57. Tiêu chí hoàn thành Mobile

```text
[ ] Login
[ ] Chat
[ ] Streaming
[ ] Conversation
[ ] File upload
[ ] Image
[ ] Vision
[ ] Memory
[ ] TTS
[ ] Settings
```

Mobile cũng không chứa model nặng.

---

# 58. Kiến trúc cuối cùng

```text
                         ┌───────────────────────┐
                         │      INTERNET/LAN     │
                         └───────────┬───────────┘
                                     │
                    ┌────────────────┼────────────────┐
                    │                │                │
                    ▼                ▼                ▼
               React Web        Android App       iOS App
                    │                │                │
                    └────────────────┼────────────────┘
                                     │
                              HTTPS / REST / SSE
                                     │
                           ┌─────────▼─────────┐
                           │      FastAPI      │
                           │   ZERO API v1     │
                           └─────────┬─────────┘
                                     │
                           ┌─────────▼─────────┐
                           │    Orchestrator   │
                           └─────────┬─────────┘
                                     │
               ┌─────────────────────┼─────────────────────┐
               │                     │                     │
               ▼                     ▼                     ▼
             Brain                 Memory                  RAG
               │                     │                     │
               │                  ChromaDB                  │
               │                                           │
               └─────────────────────┬─────────────────────┘
                                     │
                         ┌───────────┼───────────┐
                         ▼           ▼           ▼
                      Ollama      Vision       VieNeu
                        LLM        Model         TTS
                         │           │           │
                         └───────────┼───────────┘
                                     │
                              PC Hardware
                            CPU / RTX 2050
```

---

# 59. Kết luận

ZERO không nên được xây thành:

```text
UI = AI
```

mà nên xây thành:

```text
AI Core
   ↓
API
   ↓
Multiple Clients
```

Trong đó:

```text
AI Core
    = bộ não

FastAPI
    = cổng giao tiếp

React
    = Web UI

Android/iOS
    = Mobile UI
```

Lợi ích:

1. Model chỉ cần chạy ở PC/server.
2. Mobile không phải tải model nặng.
3. Web và Mobile dùng chung AI.
4. Có thể thay UI mà không thay AI.
5. Có thể thay model mà không thay client.
6. Có thể thêm client mới trong tương lai.
7. Testing rõ ràng hơn.
8. Kiến trúc dễ mở rộng hơn.

## Mục tiêu gần nhất

Không phải làm Mobile.

Không phải làm React.

Không phải mở ZERO ra Internet.

**Mục tiêu gần nhất là:**

```text
Streamlit
    ↓
AI Core
```

chuyển thành:

```text
Streamlit ─────┐
               ├──→ AI Core
FastAPI ───────┘
```

Sau đó:

```text
React ────────→ FastAPI ───→ AI Core
Mobile ───────→ FastAPI ───→ AI Core
```

Đây là nền móng để ZERO trở thành một **AI Server cá nhân chạy model local**, thay vì chỉ là một ứng dụng Streamlit.
