# Kiến trúc tổng thể — ZERO Project (Aley)

Tài liệu tra cứu toàn bộ codebase, đọc trực tiếp từ repo
`https://github.com/Resodeff/ZERO_Project` tại thời điểm viết tài liệu này.

> 📌 Xem thêm `MEMORY_ARCHITECTURE.md` để đi sâu vào riêng hệ thống bộ nhớ phân tầng
> (Episodic/Semantic/Profile/Tombstone). File này bao quát **toàn bộ** ứng dụng.

---

## ✅ 0. Đã sửa — 4 lỗi từng chặn app khởi động

Đọc trực tiếp code trong repo ban đầu phát hiện **4 lỗi import sẽ crash app ngay lập tức**
hoặc ngay khi dùng tính năng liên quan. Cả 4 đã được xác nhận và sửa xong:

| # | Lỗi | File | Trạng thái |
|---|---|---|---|
| 1 | `db_helper.py` thiếu hàm `get_embeddings_model()` (dù `brain/memory_store.py` cần) | `db_helper.py` | ✅ Đã thêm hàm, `init_chroma_vector_db()` giờ dùng chung model embedding qua hàm này |
| 2 | `utils_profile.py` — kiểm tra lại thấy **không có lỗi gì** | `utils_profile.py` | ✅ Xác nhận đúng (decorator `profile_code` hoạt động chuẩn, có công tắc `ENABLE_PROFILING`) |
| 3 | `run_dream_consolidation` dùng nhưng không import | `orchestrator/conversation_flow.py` | ✅ Đã thêm `from brain.dream import run_dream_consolidation` |
| 4 | `os` và `save_to_memory` dùng nhưng không import | `app.py` | ✅ Đã thêm `import os` và `from brain.memory import save_to_memory` |

> Lưu ý ban đầu tưởng `db_helper.py` và `utils_profile.py` không tồn tại trong repo — thực ra
> 2 file này **có tồn tại** (chỉ là chưa được đẩy lên nhánh đang đọc lúc đó), và sau khi đối
> chiếu nội dung thật, chỉ `db_helper.py` thiếu đúng 1 hàm cần dùng (`get_embeddings_model`).
> Đây là bài học: file "tồn tại" không đồng nghĩa "đủ hàm cần dùng" — luôn cần đối chiếu
> tên hàm cụ thể, không chỉ tên file.

---

## 1. Tổng quan

**ZERO** là trợ lý AI cá nhân "Aley" chạy hoàn toàn local qua **Ollama**. Giao diện chính
là **Streamlit** (`app.py`), khởi động qua `launcher.py` (ứng dụng Flet nhỏ để chọn model
Ollama trước khi mở Streamlit).

**Yêu cầu hệ thống** (theo `README.md`): RAM tối thiểu 8GB (khuyến nghị 16–32GB), ổ cứng
trống ≥10GB cho model AI, có GPU là lợi thế.

```
launcher.py (Flet — chọn model, ghi config.json)
        │
        ▼
   streamlit run app.py
        │
        ▼
   app.py — điều phối toàn bộ:
   ├── check_password() — .env: ZERO_APP_PASSWORD
   ├── init_chroma_vector_db() — db_helper.py
   ├── load_brain() — brain/core.py, kiểm tra Ollama + model đã pull chưa
   ├── render_sidebar() — ui/sidebar.py
   ├── st.chat_input(accept_file=True, file_type=[jpg,png,pdf,txt])
   └── process_ai_response() — orchestrator/conversation_flow.py
```

---

## 2. Sơ đồ luồng xử lý 1 lượt chat

```
[User gõ câu hỏi / đính kèm ảnh hoặc PDF/TXT]
        │
        ▼
  app.py: phân loại file đính kèm
  ├── Ảnh (jpg/png) → base64 vào session_state, gắn với lượt hỏi
  └── PDF/TXT → save_to_memory() ngay lập tức (Chroma), không chờ user hỏi
        │
        ▼
  orchestrator/conversation_flow.process_ai_response()
  ├── _maybe_run_dream() — check should_run_dream() (AFK ≥15 phút?)
  │     └── Nếu có → run_dream_consolidation() (brain/dream.py)
  │
  ├── Có ảnh? → _handle_image() → brain/vision.analyze_image()
  │     (2 lần gọi LLM: LLaVA mô tả ảnh → chat model trả lời dựa mô tả)
  │
  └── Không ảnh? → _resolve_intent()
        ├── is_document_query() (keyword nhanh, tool_dispatcher.py)
        └── classify_intent() (LLM router, brain/router.py, format=json)
              │
              ├── ACTION  → brain/hands.execute_action() (screenshot, giờ, volume, mở app...)
              ├── WEB     → dispatch_web_search() (weather_search hoặc search_internet/DDG)
              ├── MEMORY  → dispatch_memory_search() — TRỘN 4 nguồn:
              │             Profile + Semantic (similarity) + Chroma docs + chat gần đây
              └── CHAT    → dispatch_chat_context() (chỉ chat history gần đây)
        │
        ▼
  _generate_answer() — stream từ chain = prompt | llm | StrOutputParser()
        │
        ▼
  _finalize()
  ├── append_chat_exchange() — lưu vào chat_history.sqlite3 (kèm image_b64 nếu có)
  ├── log_episodic() — lưu vào long_term_memory.sqlite3 (nguyên liệu cho Dream)
  └── st.rerun()
```

---

## 3. Ba hệ thống lưu trữ độc lập (điểm dễ nhầm nhất)

| Hệ thống | File | DB | Mục đích |
|---|---|---|---|
| **Chat UI history** | `brain/chat_history.py` | `data/chat_history.sqlite3` | Lịch sử hiển thị UI, cap 30 tin (`MAX_STORED_MESSAGES`), có lưu `image_b64` |
| **Document RAG** | `brain/memory.py` + `db_helper.py` | `data/chroma_db/` (Chroma) | Tài liệu PDF/TXT upload, similarity search có sẵn của Chroma |
| **Tiered Long-term Memory** | `brain/memory_store.py` + `brain/dream.py` | `data/long_term_memory.sqlite3` | Episodic/Semantic/Profile/Tombstone |

`brain/tool_dispatcher.dispatch_memory_search()` trộn cả 3 khi intent = `MEMORY`.

---

## 4. Bộ nhớ phân tầng (tóm tắt — chi tiết xem `MEMORY_ARCHITECTURE.md`)

- **Episodic** → **Dream** (idle ≥15 phút) → **Semantic + Profile**, có:
  - Dedup/reinforcement (similarity ≥0.90)
  - Conflict resolution (similarity 0.55–0.90 → hỏi LLM → supersede fact cũ)
  - Confidence decay (half-life 30 ngày, tính lazy lúc đọc)
  - Cap episodic 500 dòng (ưu tiên xóa dòng đã consolidated)
- **Hard Forget** → ghi tombstone (hash), chặn Dream tái tạo lại
- **Management Panel**: `pages/memory_manage.py` (Streamlit multi-page, tự nhận diện qua thư mục `pages/`)

---

## 5. Cấu trúc thư mục & vai trò từng file

### 🟢 Đang hoạt động (được `app.py` import trực tiếp hoặc gián tiếp)

| File | Vai trò |
|---|---|
| `app.py` | Entry point Streamlit — điều phối toàn bộ UI + luồng chính |
| `db_helper.py` | `init_chroma_vector_db()`, `get_embeddings_model()` (đã bổ sung — dùng chung cho Chroma và Tiered Memory) |
| `launcher.py` | GUI Flet để chọn model Ollama, ghi `config.json`, chạy `streamlit run app.py` |
| `debug_zero.py` | Ghi toàn bộ `print()`/`logging` vào `data/logs/debug_zero.log` |
| `brain/core.py` | `load_brain()` — khởi tạo LLM qua LangChain `Ollama`, verify model đã pull |
| `brain/model_config.py` | Đọc `config.json` → `get_chat_model_id()`; `get_vision_model_id()` cố định `qwen3-vl:4b` |
| `brain/app_secrets.py` | Đọc `ZERO_APP_PASSWORD` từ `.env` |
| `brain/personality.py` | Biến `computer` — system prompt định hình tính cách Aley (tiếng Anh, ép trả lời tiếng Việt) |
| `brain/chat_history.py` | Lịch sử chat UI (SQLite), có migration `image_b64` |
| `brain/memory.py` | Document RAG qua Chroma — `save_to_memory`, `search_documents` |
| `brain/memory_store.py` | Lõi Tiered Memory — schema + toàn bộ CRUD/dedup/conflict/decay/cap |
| `brain/dream.py` | Gọi LLM rút episodic → semantic + profile (JSON format) |
| `brain/router.py` | LLM intent router (`WEB`/`MEMORY`/`CHAT`), validate whitelist nhãn |
| `brain/tool_dispatcher.py` | `dispatch_web_search` / `dispatch_memory_search` / `dispatch_chat_context` |
| `brain/hands.py` | Thực thi ACTION (screenshot, giờ, volume, mở app/YouTube), có LLM fallback JSON |
| `brain/tools.py` | `weather_search`, `search_internet` (DuckDuckGo) |
| `brain/vision.py` | `analyze_image()` — 2-bước LLaVA→chat, có persona + chống bịa khi thiếu info |
| `brain/speeach.py` | STT (Google Speech) + `text_to_speech()` (gọi `tts_edge.py`) |
| `brain/tts_edge.py` | Edge-TTS với fallback gTTS nếu Edge bị chặn |
| `orchestrator/conversation_flow.py` | Điều phối chính 1 lượt hỏi — Dream trigger + episodic logging + intent routing (đã fix import `run_dream_consolidation`) |
| `ui/sidebar.py` | Sidebar: model status, DB status, mic recorder |
| `ui/audio_panel.py` | Nút phát TTS cho câu trả lời gần nhất |
| `pages/memory_manage.py` | Management Panel — xem/sửa/xóa ký ức qua UI |
| `utils_profile.py` | `profile_code` — decorator đo hiệu năng (cProfile), tắt qua `ENABLE_PROFILING = False`, dùng trên `process_ai_response` |

### 🟡 Tồn tại nhưng KHÔNG được import ở đâu (dead / orphaned code)

| File | Ghi chú |
|---|---|
| `memory.py`, `router.py`, `sidebar.py`, `vision.py`, `hands.py`, `personality.py`, `core.py`, `speeach.py`, `tools.py`, `conversation_flow.py` (tất cả ở **root**, không phải trong `brain/`) | Bản cũ trước khi refactor vào package `brain/`+`orchestrator/`. Nội dung **khác** bản trong `brain/` (đã diff). Không ai import — an toàn xóa nếu muốn dọn repo. |
| `ui/chat_panel.py` | **Có lỗi cú pháp** (`import x.y import z` sai cú pháp Python), tham chiếu biến chưa định nghĩa (`get_model`, `st`, `logging`...). Không được import ở đâu — bản nháp bỏ dở. |
| `hearing.py` / `brain/hearing.py` | File rỗng (0 byte), placeholder chưa dùng. |
| `brain/tools_search.py` | Định nghĩa JSON schema cho tool-calling nhưng không thấy nơi nào import/dùng. |
| `main.py` | App **Flet** hoàn chỉnh riêng biệt (chat bubble UI, TTS, vision, action...) — vẫn dùng `brain.*` nhưng gọi `save_history_to_memory()` (chỉ tồn tại ở **root** `memory.py`, KHÔNG có trong `brain/memory.py`) → sẽ crash nếu chạy. Có vẻ là bản UI thử nghiệm trước khi chuyển hẳn sang Streamlit. |

### 🔵 Đã thiết kế nhưng CHƯA có trong repo

| File dự kiến | Trạng thái |
|---|---|
| `semantic_router.py`, `router_config.py` | Router dùng embedding (Tier 2, nhanh/rẻ hơn LLM) — đã sửa bug lúc thiết kế nhưng **chưa từng được đẩy lên repo này**, và cũng chưa nối vào `_resolve_intent()`. |
| `.env.example` | `brain/app_secrets.py` báo lỗi hướng dẫn copy từ file này, nhưng file mẫu không tồn tại trong repo — người dùng mới sẽ không biết định dạng `.env` cần gì. |

---

## 6. Bảng ngưỡng & hằng số quan trọng (tra cứu nhanh)

| Hằng số | Giá trị | File |
|---|---|---|
| `MAX_STORED_MESSAGES` | 30 | `brain/chat_history.py` |
| `MAX_UI_MESSAGES` | 34 | `brain/chat_history.py` |
| `RECENT_MESSAGES_FOR_MEMORY` | 20 | `brain/chat_history.py` |
| `IDLE_THRESHOLD_SECONDS` | 900 (15 phút) | `brain/memory_store.py` |
| `MAX_EPISODIC_MEMORIES` | 500 | `brain/memory_store.py` |
| `DEDUP_SIMILARITY_THRESHOLD` | 0.90 | `brain/memory_store.py` |
| `CONFLICT_CHECK_MIN_SIMILARITY` | 0.55 | `brain/memory_store.py` |
| `CONFIDENCE_HALF_LIFE_DAYS` | 30 | `brain/memory_store.py` |
| `CONFIDENCE_DECAY_FLOOR` | 0.05 | `brain/memory_store.py` |
| Ngưỡng similarity retrieval | 0.35 | `search_semantic_memories_by_similarity()` |
| `chunk_size` / `chunk_overlap` (RAG) | 1000 / 200 | `brain/memory.py` |
| Model chat mặc định | `llama3` | `brain/model_config.py` (`_DEFAULT_CHAT_MODEL`) |
| Model vision cố định | `qwen3-vl:4b` | `brain/model_config.py` (`_VISION_MODEL`) |
| Model embedding | `nomic-embed-text` | `db_helper.py` (`get_embeddings_model()`) |

---

## 7. Checklist để chạy được app từ đầu

1. ~~Sửa 4 lỗi import ở mục 0~~ — **đã sửa xong**, không cần làm lại.
2. Tạo file `.env` ở root với `ZERO_APP_PASSWORD=<mật khẩu bạn muốn>`.
3. Cài Ollama, pull model chat (mặc định `llama3`) + model vision (`qwen3-vl:4b`) + `nomic-embed-text`.
4. `pip install -r requirements.txt`.
5. Chạy `python launcher.py` (chọn model, tự mở Streamlit) **hoặc** thẳng `streamlit run app.py`.
6. (Tùy chọn) Dọn dẹp các file dead code ở mục 5 để repo gọn hơn.

---

*Tài liệu phản ánh trạng thái repo tại thời điểm đọc. Nếu sửa các lỗi ở mục 0 hoặc dọn dead code, nhớ cập nhật lại tài liệu này.*
