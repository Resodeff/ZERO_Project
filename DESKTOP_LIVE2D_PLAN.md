# Kế hoạch: Chuyển ZERO sang Desktop App (Electron + TypeScript + Live2D)

Tài liệu kế hoạch cho việc thay giao diện Streamlit (chạy trong trình duyệt) bằng
1 ứng dụng desktop thật sự, có avatar Live2D tương tác với Aley.

---

## 1. Quyết định kiến trúc đã chốt

| Quyết định | Lựa chọn | Lý do |
|---|---|---|
| Framework desktop | **Electron** | Quen thuộc, cộng đồng lớn, dễ tuyển thêm người hỗ trợ sau này nếu cần |
| Logic Python hiện tại (`brain/`, `memory_store`, Ollama...) | **Giữ nguyên, bọc thành local server** (FastAPI + WebSocket) | Tránh viết lại hàng nghìn dòng logic đã ổn định (Dream, dedup, conflict, decay...) sang Node — rủi ro bug mới rất cao, lợi ích thấp |
| Model Live2D | Đã có sẵn `.model3.json` + textures | Sẵn sàng dùng ngay ở Phase 0 |
| Thư viện Live2D cho TS | `pixi-live2d-display` (chạy trên `pixi.js`) | Thư viện TS phổ biến nhất cho Live2D Cubism 3/4 trên web/Electron |

---

## 2. Kiến trúc tổng thể

```
┌─────────────────────────────────────────────┐
│              ELECTRON APP                    │
│                                               │
│  ┌─────────────┐         ┌─────────────────┐ │
│  │ Main Process│ spawn   │ Renderer Process│ │
│  │ (Node.js)   │────────▶│ (TypeScript)     │ │
│  │             │         │                  │ │
│  │ - Quản lý   │         │ - Live2D avatar  │ │
│  │   vòng đời  │         │   (pixi-live2d)  │ │
│  │   Python    │         │ - Chat UI        │ │
│  │   subprocess│         │ - Memory Panel   │ │
│  │ - Cửa sổ app│         │ - Ghi âm mic     │ │
│  └──────┬──────┘         │ - Phát TTS       │ │
│         │                └────────┬─────────┘ │
│         │ spawn                   │ preload.ts │
│         │                         │ (contextBridge, IPC an toàn)
│         ▼                         │            │
└─────────┼─────────────────────────┼────────────┘
          │                         │
          ▼                         ▼ WebSocket (chat stream)
   ┌─────────────────────────────────────┐      REST (CRUD, upload, TTS/STT)
   │   PYTHON BACKEND (FastAPI/uvicorn)   │◀─────────────────────────────┘
   │   — chạy local, KHÔNG mở ra internet │
   │                                       │
   │  server.py (MỚI — thay app.py)       │
   │  ├── WebSocket /ws/chat              │
   │  ├── REST /api/upload, /api/tts,     │
   │  │   /api/stt, /api/memory/*         │
   │  │                                    │
   │  ├── orchestrator/conversation_flow.py│ (sửa: bỏ st.*, dùng callback/yield)
   │  ├── brain/* (GIỮ NGUYÊN gần như 100%)│
   │  │    core, router, hands, tools,     │
   │  │    vision, memory, memory_store,   │
   │  │    dream, chat_history, speeach... │
   │  └── db_helper.py (GIỮ NGUYÊN)        │
   └──────────────┬────────────────────────┘
                  │
                  ▼
     Ollama (local) + SQLite (chat_history, long_term_memory)
     + Chroma (documents)
     — TOÀN BỘ KHÔNG ĐỔI, vẫn đúng như hiện tại
```

**Điểm mấu chốt:** ranh giới thay đổi nằm ở lớp UI (`app.py`, `ui/*`, `pages/*` bị thay
thế hoàn toàn) và lớp điều phối (`orchestrator/conversation_flow.py` cần viết lại phần
giao tiếp UI, giữ nguyên phần logic quyết định). Toàn bộ `brain/` gần như không đổi.

---

## 3. Danh sách API cần dựng ở backend (FastAPI)

| Endpoint | Method | Thay thế cho | Map tới hàm Python có sẵn |
|---|---|---|---|
| `/ws/chat` | WebSocket | `st.chat_input` + `st.chat_message` streaming | `process_ai_response()` (viết lại phần yield thay vì `st.write`) |
| `/api/auth/login` | POST | `check_password()` | `require_app_password()` |
| `/api/upload/image` | POST | `chat_input(file_type=[jpg,png])` | `analyze_image()` |
| `/api/upload/document` | POST | `chat_input(file_type=[pdf,txt])` | `save_to_memory()` |
| `/api/audio/stt` | POST | `mic_recorder` + `speech_to_text()` | `speech_to_text()` |
| `/api/audio/tts` | POST | `render_tts_controls()` | `text_to_speech()` (trong `tts_edge.py`) |
| `/api/chat/history` | GET | `load_ui_messages()` | `load_ui_messages()` |
| `/api/memory/profile` | GET/PUT/DELETE | Tab "Hồ sơ" trong Panel | `get_profile()`, `upsert_profile_fact()`, `hard_forget()` |
| `/api/memory/semantic` | GET/PUT/DELETE | Tab "Tri thức dài hạn" | `search_semantic_memories()`, `edit_semantic_content()`, `hard_forget()` |
| `/api/memory/dream` | POST | Nút "Chạy Dream ngay" | `run_dream_consolidation()` |
| `/api/memory/superseded` | GET/POST | Tab "Đã lỗi thời" | `list_superseded_memories()`, `revive_semantic()` |
| `/api/memory/tombstones` | GET | Tab "Nhật ký đã xóa" | `list_tombstones()` |
| `/api/memory/stats` | GET | Các `st.metric()` đầu Panel | `count_pending_episodic()`, `count_total_episodic()` |

---

## 4. Vấn đề cần lưu ý — KHÔNG đơn giản là "cắm API vào"

`orchestrator/conversation_flow.py` hiện **gắn chặt vào Streamlit**, không thể tái sử
dụng nguyên vẹn:

```python
st.spinner("Aley đang suy nghĩ...")   # → phải đổi thành emit "status" event qua WebSocket
st.caption("🌐 Quyết định: ...")       # → tương tự, emit event
st.write(response)                     # → emit qua WebSocket thay vì render trực tiếp
response_placeholder.markdown(...)     # → phải đổi chain.stream() thành async generator,
                                        #    yield từng chunk qua WebSocket
st.session_state.messages              # → state giờ nằm ở FRONTEND (Electron), không phải
                                        #    session Streamlit nữa
st.rerun()                             # → không còn khái niệm rerun, frontend tự update UI
                                        #    khi nhận message qua WebSocket
```

→ Cần viết lại `process_ai_response()` thành dạng **async generator** (`yield` từng
sự kiện: `{"type": "status", "text": "..."}`, `{"type": "token", "text": "..."}`,
`{"type": "done", "final_answer": "..."}`), WebSocket handler trong `server.py` sẽ
`async for` và gửi từng event xuống frontend. Đây là phần việc **nặng nhất** của cả kế
hoạch, không phải phần Live2D.

---

## 5. Cấu trúc thư mục dự kiến

```
ZERO_Project/
├── backend/                     ← Python (hầu hết là code cũ chuyển vào đây)
│   ├── server.py                ← MỚI, thay app.py
│   ├── brain/                   ← gần như giữ nguyên
│   ├── orchestrator/
│   │   └── conversation_flow.py ← SỬA: async generator thay vì st.*
│   ├── db_helper.py
│   ├── data/
│   └── requirements.txt
│
└── desktop/                     ← MỚI — Electron + TS
    ├── package.json
    ├── electron/
    │   ├── main.ts              ← spawn Python subprocess, quản lý cửa sổ
    │   └── preload.ts           ← contextBridge, IPC an toàn
    ├── src/                     ← renderer (TypeScript)
    │   ├── live2d/
    │   │   ├── Live2DStage.ts   ← wrap pixi-live2d-display
    │   │   └── lipSync.ts       ← đồng bộ miệng theo audio TTS
    │   ├── chat/
    │   │   ├── ChatWindow.ts
    │   │   └── wsClient.ts      ← client WebSocket /ws/chat
    │   ├── memoryPanel/         ← rebuild lại Management Panel bằng TS
    │   └── audio/
    │       ├── micRecorder.ts
    │       └── ttsPlayer.ts
    ├── assets/
    │   └── live2d/              ← model3.json + textures của bạn
    └── electron-builder.yml
```

---

## 6. Lộ trình triển khai (theo giai đoạn — khuyến nghị làm tuần tự)

| Phase | Nội dung | Kết quả kiểm tra được |
|---|---|---|
| **0** | Setup Electron + TS (Vite), load model Live2D tĩnh lên màn hình | Thấy avatar đứng yên, không cần backend |
| **1** | Viết `server.py` (FastAPI) bọc quanh `brain/` hiện có, test qua `curl`/Postman, CHƯA đụng Electron | `curl` gọi `/api/memory/profile` trả JSON đúng |
| **2** | Viết lại `process_ai_response()` thành async generator, nối `/ws/chat` | Test chat qua tool như `websocat`, thấy stream từng token |
| **3** | Nối renderer (TS) ↔ WebSocket, hiển thị chat cơ bản (text-only), CHƯA có Live2D phản ứng | Chat qua lại được trong cửa sổ Electron |
| **4** | Nối ảnh + upload PDF/TXT qua REST | Đính kèm ảnh/file từ desktop app hoạt động |
| **5** | Nối audio: ghi âm (MediaRecorder API) → `/api/audio/stt`, và `/api/audio/tts` → phát audio + lip-sync Live2D | Nói chuyện bằng giọng nói, avatar mấp máy miệng theo |
| **6** | Rebuild Memory Management Panel bằng TS, gọi các endpoint `/api/memory/*` | Sửa/xóa/xem ký ức từ desktop app |
| **7** | Đóng gói: `electron-builder` cho Electron, PyInstaller cho Python backend (sidecar, người dùng không cần cài Python riêng) | Có file cài đặt `.exe`/`.dmg` chạy được trên máy sạch |

**Khuyến nghị:** làm xong Phase 0 + Phase 1 trước rồi mới quyết có tiếp tục không —
2 phase này đã trả lời được câu hỏi rủi ro nhất ("Live2D có chạy mượt trong Electron
không?" và "Bọc FastAPI quanh code cũ có dễ như dự tính không?") mà chưa tốn công viết
lại toàn bộ `conversation_flow.py`.

---

## 7. Rủi ro & lưu ý quan trọng

- **Cubism Core SDK cần tải riêng.** `pixi-live2d-display` không đi kèm sẵn do giấy phép
  của Live2D — phải tải Cubism Core từ trang chủ Live2D và tự thêm vào project.
- **Giấy phép Live2D Cubism** — kiểm tra lại điều khoản sử dụng cho mục đích của bạn
  (cá nhân/thương mại) trước khi phát hành rộng rãi.
- **Kích thước gói cài đặt sẽ tăng đáng kể** — Electron runtime (~100-150MB) + Python
  đóng gói qua PyInstaller (thêm ~100-200MB tùy dependency như `langchain`, `chromadb`).
- **Bind server ở `127.0.0.1` (localhost) only**, không mở port ra ngoài — vì đây là
  server local phục vụ riêng app desktop, không cần expose ra mạng.
- **Vòng đời process:** Electron main process phải đảm bảo kill Python subprocess khi
  đóng app (tránh process Python treo lại chạy nền tốn RAM).
- **State quản lý ở đâu?** Sau khi bỏ Streamlit, `st.session_state` không còn — toàn bộ
  state UI (tin nhắn đang hiển thị, trạng thái đăng nhập...) chuyển sang quản lý ở
  renderer (TS), chỉ dữ liệu bền vững (chat history, memory) mới nằm ở backend/SQLite.
- **Debug khó hơn 1 chút** vì giờ có 2 process riêng biệt (Electron + Python) thay vì
  1 process Streamlit duy nhất — nên giữ log riêng cho từng bên trong lúc dev.

---

## 8. Việc CHƯA cần làm trong kế hoạch này (ngoài phạm vi)

- Không cần đổi launcher.py logic chọn model — có thể giữ nguyên ý tưởng, chỉ cần đổi
  lệnh cuối từ `streamlit run app.py` thành khởi động Electron app.
- Không cần đổi schema DB (`chat_history.sqlite3`, `long_term_memory.sqlite3`,
  `chroma_db/`) — giữ nguyên 100%.
- Chưa cần tính đa nền tảng (Mac/Linux) ngay từ đầu nếu bạn chỉ dùng Windows — có thể
  build riêng cho Windows trước, mở rộng `electron-builder` config sau.

---

*Đây là kế hoạch, chưa phải code. Khi sẵn sàng bắt đầu, nên làm từng Phase theo thứ tự
ở mục 6 — đừng nhảy thẳng vào Phase 3+ trước khi Phase 0/1 đã chạy ổn, vì đó là 2 phase
xác nhận rủi ro kỹ thuật lớn nhất của toàn bộ kế hoạch.*
