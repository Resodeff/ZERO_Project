# Kiến trúc Bộ nhớ Phân tầng của Aley (ZERO)

Tài liệu tra cứu cho hệ thống bộ nhớ dài hạn được xây dựng trong đợt nâng cấp
"Trí nhớ phân tầng — Tự tổng hợp ký ức — Consolidation — Hard Forget & Tombstone".

---

## 1. Ba hệ thống lưu trữ riêng biệt trong app (tránh nhầm lẫn)

App hiện có **3 hệ thống lưu trữ độc lập**, phục vụ 3 mục đích khác nhau. Đây là nguồn nhầm lẫn dễ gặp nhất khi tra cứu lại code sau này:

| Hệ thống | File chính | DB | Mục đích |
|---|---|---|---|
| **Chat UI history** | `chat_history.py` | `data/chat_history.sqlite3` | Lịch sử hiển thị trên giao diện chat, cap 30 tin nhắn (`MAX_STORED_MESSAGES`) |
| **Document RAG** | `memory.py` + `db_helper.py` | `data/chroma_db/` (Chroma) | Tài liệu PDF/TXT người dùng upload, tìm bằng similarity search có sẵn của Chroma |
| **Tiered Long-term Memory** *(mới)* | `brain/memory_store.py` + `brain/dream.py` | `data/long_term_memory.sqlite3` | Episodic/Semantic/Profile/Tombstone — chủ đề của tài liệu này |

> Ba hệ thống **không dùng chung DB**, nhưng `tool_dispatcher.dispatch_memory_search` trộn kết quả cả 3 lại khi intent = `MEMORY`.

---

## 2. Sơ đồ tổng thể — Kiến trúc Tiered Memory

```
[Mỗi lượt hội thoại]
        │
        ▼
  log_episodic()  ──────────────► episodic_memories (raw, consolidated=0)
        │
        ▼ (đầu MỖI request mới, trước khi xử lý câu hỏi)
  should_run_dream()?  ── so sánh last_activity_ts với now, ngưỡng 15 phút
        │ (true = user vừa AFK xong)
        ▼
   run_dream_consolidation()
   ├── Gom episodic chưa consolidate (get_pending_episodic)
   ├── Gọi LLM (format=json) → rút semantic_facts[] + profile_updates[]
   ├── Với mỗi fact:
   │     ├── save_semantic_memory()
   │     │     ├── Tính embedding (nomic-embed-text qua db_helper)
   │     │     ├── similarity ≥ 0.90 với fact cũ? → REINFORCE (không tạo mới)
   │     │     ├── similarity 0.55–0.90? → hỏi LLM có mâu thuẫn không
   │     │     │     ├── Có mâu thuẫn → supersede fact cũ, lưu fact mới
   │     │     │     └── Không → lưu fact mới độc lập
   │     │     └── Check tombstone trước khi lưu (chặn tái tạo ký ức đã Hard Forget)
   │     └── upsert_profile_fact() (tương tự, không có similarity/conflict check)
   ├── mark_episodic_consolidated() — đánh dấu đã xử lý
   └── touch_activity() — reset mốc hoạt động
        │
        ▼
  [Xử lý câu hỏi hiện tại như bình thường]
```

---

## 3. Schema DB (`data/long_term_memory.sqlite3`)

### `episodic_memories`
| Cột | Ý nghĩa |
|---|---|
| `content` | Nội dung thô (vd: `"User: ... \| Aley: ..."`) |
| `source_ref` | Tham chiếu nguồn gốc (tùy chọn) |
| `ts` | Thời điểm ghi |
| `consolidated` | 0 = chờ Dream, 1 = đã xử lý |

Cap: **500 dòng** (`MAX_EPISODIC_MEMORIES`). Khi vượt, ưu tiên xóa dòng đã `consolidated=1` trước; chỉ xóa dòng `consolidated=0` nếu buộc phải (kèm log cảnh báo — dấu hiệu Dream đang lỗi/dồn ứ).

### `semantic_memories`
| Cột | Ý nghĩa |
|---|---|
| `content` | Tri thức đã khái quát hóa |
| `content_hash` | SHA-256 (lowercase+strip) — dùng để đối chiếu tombstone |
| `confidence` | Độ tin cậy **gốc** (không đổi, giữ làm lịch sử) |
| `scope` | `general` / `ca_nhan` / `cong_viec` / `tam_thoi` |
| `derived_from` | Danh sách ID episodic gốc, gộp dần khi reinforce |
| `embedding` | JSON list[float] — dùng cho similarity search & dedup |
| `reinforcement_count` | Số lần được củng cố (mặc định 1) |
| `last_reinforced_at` | Mốc thời gian dùng để tính confidence decay |
| `status` | `active` / `superseded` / `tombstoned` |

### `user_profile`
Tương tự semantic nhưng có `key` (unique, dùng upsert) + `category` (`so_thich`/`thong_tin_ca_nhan`/`muc_tieu`/`cam_ket`/`khac`). **Không** có embedding/dedup/conflict-check (đơn giản hơn vì key đã unique sẵn).

### `tombstones`
Ghi `target_type` + `target_content_hash` + `reason` + `deleted_at` mỗi khi Hard Forget. Dùng để **chặn Dream tái tạo lại** đúng nội dung đã bị xóa (kiểm tra qua `is_tombstoned()` trước mọi lần ghi).

### `activity_log`
Chỉ 1 dòng, lưu `last_activity_ts` — dùng để tính "đã nhàn rỗi bao lâu" cho việc trigger Dream.

---

## 4. Các ngưỡng (threshold) quan trọng — tra cứu nhanh

| Hằng số | Giá trị | Ý nghĩa | Nằm ở |
|---|---|---|---|
| `IDLE_THRESHOLD_SECONDS` | 15 phút | Nhàn rỗi bao lâu thì trigger Dream | `memory_store.py` |
| `MAX_EPISODIC_MEMORIES` | 500 | Cap tổng dòng episodic | `memory_store.py` |
| `DEDUP_SIMILARITY_THRESHOLD` | 0.90 | Similarity để coi là "cùng ý" → reinforce | `memory_store.py` |
| `CONFLICT_CHECK_MIN_SIMILARITY` | 0.55 | Similarity tối thiểu để nghi ngờ mâu thuẫn → hỏi LLM | `memory_store.py` |
| `CONFIDENCE_HALF_LIFE_DAYS` | 30 ngày | Sau mỗi 30 ngày không củng cố, confidence hiệu lực còn ~50% | `memory_store.py` |
| `CONFIDENCE_DECAY_FLOOR` | 0.05 | Confidence hiệu lực không bao giờ về 0 tuyệt đối | `memory_store.py` |
| Ngưỡng similarity khi retrieval | 0.35 | Dưới mức này coi là "không liên quan" tới câu hỏi | `search_semantic_memories_by_similarity()` |
| `min_confidence` khi trả lời | 0.5 | Lọc theo confidence **hiệu lực** (đã decay) | Gọi từ `tool_dispatcher.py` |

**Công thức decay:** `confidence_hiệu_lực = max(FLOOR, confidence_gốc × 0.5^(số_ngày / HALF_LIFE))`

---

## 5. Danh sách hàm quan trọng trong `memory_store.py`

| Hàm | Dùng khi nào |
|---|---|
| `log_episodic()` | Sau mỗi lượt hội thoại (gọi từ `conversation_flow._finalize`) |
| `should_run_dream()` / `touch_activity()` | Đầu mỗi request, để check/trigger Dream |
| `save_semantic_memory()` | Dream gọi để lưu fact — **tự động** dedup/reinforce + conflict-check |
| `search_semantic_memories_by_similarity()` | Trả lời câu hỏi thật — có xếp hạng theo similarity + decay |
| `search_semantic_memories()` | **Chỉ dùng cho Panel** — liệt kê toàn bộ, không xếp hạng |
| `upsert_profile_fact()` | Ghi/cập nhật 1 fact hồ sơ người dùng (theo key) |
| `hard_forget()` | Xóa vĩnh viễn + ghi tombstone (KHÔNG THỂ hoàn tác) |
| `revive_semantic()` | Hoàn tác trạng thái `superseded` (KHÔNG dùng được cho tombstoned) |
| `manually_reinforce_semantic()` | Reset decay clock thủ công từ Panel |
| `backfill_missing_embeddings()` | Tính bù embedding cho ký ức lưu trước khi có similarity search |

---

## 6. File liên quan & vai trò

| File | Vai trò |
|---|---|
| `brain/memory_store.py` | Lõi: schema + toàn bộ CRUD/dedup/conflict/decay/cap |
| `brain/dream.py` | Gọi LLM để rút episodic → semantic + profile |
| `pages/1_🧠_Quan_ly_Ky_uc.py` | Management Panel (Streamlit multi-page, tự nhận diện) |
| `conversation_flow.py` | Nối Dream trigger + episodic logging vào luồng chat chính |
| `tool_dispatcher.py` | `dispatch_memory_search` trộn Profile + Semantic + Chroma docs + chat gần đây |
| `db_helper.py` | `get_embeddings_model()` — model embedding dùng chung (Chroma + memory_store) |
| `semantic_router.py` + `router_config.py` | **Chưa nối vào luồng chính** (đang ở nhánh riêng, dự định dùng embedding để route intent nhanh hơn LLM router hiện tại — xem mục 8) |

---

## 7. Cách dùng Management Panel

Truy cập qua sidebar navigation (Streamlit tự thêm khi có thư mục `pages/`). Cần đăng nhập ở trang chính trước (dùng chung `st.session_state.password_correct`).

- **🌙 Chạy Dream ngay** — trigger consolidation thủ công, không cần chờ AFK.
- **Tab Hồ sơ / Tri thức dài hạn** — sửa nội dung/scope/confidence, hoặc Hard Forget (có xác nhận 2 bước).
- **✅ Vẫn đúng (reset decay)** — xác nhận thủ công 1 ký ức còn giá trị, reset decay clock.
- **Tab Đã lỗi thời** — xem các fact bị supersede do phát hiện mâu thuẫn, có thể Khôi phục.
- **Tab Nhật ký đã xóa** — audit trail các lần Hard Forget (chỉ lưu hash, không lộ nội dung gốc).

---

## 8. Việc còn dang dở / hướng phát triển tiếp theo

- **`semantic_router.py`/`router_config.py` chưa tích hợp** vào `conversation_flow._resolve_intent` (hiện vẫn dùng LLM router trong `router.py`). Nếu muốn dùng embedding-router làm Tier 2 (nhanh hơn, rẻ hơn LLM) cần nối thêm.
- **`user_profile` chưa có dedup/conflict-check** như semantic memory (dựa vào `key` unique nên rủi ro thấp hơn, nhưng nếu Dream đặt tên key không nhất quán giữa các lần chạy, vẫn có thể tạo nhiều key gần giống nhau).
- **Dream chạy đồng bộ**, có thể gây độ trễ cho request đầu tiên sau khi AFK nếu episodic tồn đọng nhiều — cân nhắc threading nếu thấy khó chịu.
- **Đa người dùng**: toàn bộ schema giả định 1 user duy nhất (không có `user_id`), giống cách `chat_history.py` đang thiết kế.

---

*Tài liệu này phản ánh trạng thái code tại thời điểm hoàn thành đợt nâng cấp. Nếu chỉnh sửa `memory_store.py` sau này, nhớ cập nhật lại bảng ngưỡng ở mục 4.*
