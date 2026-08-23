# Tóm tắt Hệ thống Kiểm thử ZERO — Unit Test & E2E Test

Tài liệu tra cứu nhanh: 2 bộ test hoạt động ra sao, khác nhau ở đâu, và để lại gì sau khi chạy.

---

## 1. Bảng so sánh nhanh (đọc cái này trước)

| | `tests/unit/` | `tests/e2e/` |
|---|---|---|
| Công nghệ | `pytest` thuần | `pytest` + `Playwright` (điều khiển trình duyệt thật) |
| Input | Gọi thẳng hàm Python với data giả lập | Mô phỏng thao tác người dùng thật trên UI |
| **Ollama** | ❌ **OFF** — giả lập (mock), không gọi mạng | ✅ **ON** — bắt buộc phải chạy thật |
| App Streamlit có cần chạy? | ❌ Không | ✅ Có (mở riêng ở cửa sổ khác) |
| Tốc độ | Cực nhanh (35 test < 1 giây) | Chậm (mỗi test vài giây tới cả phút) |
| Có tạo bản lưu (DB) không? | ❌ Không — dùng file tạm, **tự xóa** sau mỗi test | ✅ Có — ghi vào `data_test/`, **KHÔNG tự xóa** |
| Test cái gì | Đúng/sai của 1 hàm logic | Đúng/sai của cả chuỗi (UI → Python → Ollama → DB → hiển thị lại) |

---

## 2. Công nghệ Playwright là gì

**Playwright** — thư viện mã nguồn mở của Microsoft, cho phép code **điều khiển trình duyệt thật** (Chromium/Firefox/WebKit) như người dùng thật: mở trang, gõ chữ, bấm nút, đọc nội dung hiển thị.

Trong dự án này dùng ở chế độ **"thuần"** (không qua AI/MCP) — nghĩa là:
- Kịch bản test **cố định do người viết** (không tự AI thích nghi khi UI đổi).
- Chạy lại **miễn phí, không giới hạn số lần**, không tốn API call nào.
- Tích hợp với `pytest` qua plugin `pytest-playwright`, cung cấp sẵn fixture `page` (đại diện cho 1 tab trình duyệt) để dùng trong test.

**Cách Playwright "tìm" phần tử trên trang** (dùng trong `test_chat.py`/`test_memory_panel.py`):
- `get_by_test_id(...)` — tìm theo thuộc tính `data-testid` (Streamlit tự gắn sẵn, vd `stChatInputTextArea`).
- `get_by_text(...)` / `get_by_role(...)` — tìm theo chữ hiển thị hoặc vai trò (nút, tab, ô nhập...).
- `.click()`, `.fill()`, `.press("Enter")` — mô phỏng thao tác.
- `.wait_for(timeout=...)` — chờ 1 phần tử xuất hiện (quan trọng vì Ollama trả lời cần thời gian, không phải tức thì như test logic).

---

## 3. Quy trình Unit Test (`tests/unit/`)

```
INPUT                          XỬ LÝ BÊN TRONG                    OUTPUT
─────                          ────────────────                   ──────
Gọi thẳng hàm Python      →    brain/memory_store.py,        →    assert đúng/sai
với data hardcode trong         brain/dream.py,                    (PASS/FAIL in ra
file test (vd:                  brain/router.py,                   terminal)
"User thích cà phê")            brain/tool_dispatcher.py
                                 CHẠY THẬT (không phải bản
                                 giả lập riêng)

                            →   Ollama: KHÔNG gọi thật.
                                 monkeypatch/mock thay thế:
                                 - _embed_text() → trả vector
                                   giả lập cho trước
                                 - ollama.chat() → trả JSON
                                   giả lập cho trước
                                 (dùng unittest.mock.patch /
                                 pytest monkeypatch)

                            →   DB: dùng SQLite file TẠM
                                 (pytest tmp_path fixture) —
                                 vẫn chạy đúng schema/SQL thật,
                                 chỉ khác là file nằm ở thư mục
                                 tạm của hệ điều hành

                            →   KẾT XUẤT: KHÔNG tạo bản lưu
                                 nào tồn tại sau khi test xong.
                                 File tạm tự bị dọn dẹp khi
                                 pytest kết thúc (cơ chế chuẩn
                                 của tmp_path). Chỉ còn lại kết
                                 quả PASS/FAIL trên terminal.
```

**Vì sao thiết kế "OFF Ollama"?** Để test chạy **nhanh, ổn định, lặp lại y hệt mỗi lần** — không phụ thuộc việc Ollama có đang chạy hay không, không phụ thuộc model trả lời ngẫu nhiên khác nhau giữa các lần chạy. Test chỉ tập trung hỏi: *"nếu Ollama trả về đúng X, code có xử lý đúng thành Y không?"*

---

## 4. Quy trình E2E Test (`tests/e2e/`)

```
INPUT                          XỬ LÝ BÊN TRONG                    OUTPUT
─────                          ────────────────                   ──────
Playwright mô phỏng        →   Trình duyệt Chromium thật     →    Giao diện cập nhật
thao tác người dùng:            mở app.py (Streamlit)               thật (kiểm tra
- Gõ chữ vào ô chat              đang chạy ở cửa sổ riêng            bằng .wait_for())
- Bấm nút gửi                    ("ZERO TEST APP")
- Đính kèm file ảnh/PDF
  (tạo file thật bằng PIL   →   Ollama: BẮT BUỘC ĐANG CHẠY
  trong lúc test)                THẬT (ON) — gọi model chat/
- Bấm nút trong Panel            vision/embedding thật, có
                                 độ trễ thật, câu trả lời
                                 thật (không giả lập)

                            →   Toàn bộ pipeline THẬT chạy:
                                 app.py → orchestrator/
                                 conversation_flow.py →
                                 brain/router.py (routing) →
                                 brain/tool_dispatcher.py →
                                 brain/memory_store.py →
                                 brain/dream.py (nếu trigger)

                            →   DB: ghi vào thư mục RIÊNG
                                 data_test/ (qua biến môi
                                 trường ZERO_DATA_DIR,
                                 CHROMA_DB_PATH) — KHÔNG đụng
                                 vào data/ thật của bạn

                            →   KẾT XUẤT: CÓ tạo bản lưu thật,
                                 và KHÔNG tự xóa sau khi test
                                 xong:
                                 - data_test/chat_history.sqlite3
                                 - data_test/long_term_memory.sqlite3
                                 - data_test/chroma_db/
                                 Giữ lại để bạn có thể tự mở
                                 xem (vd bằng DB Browser for
                                 SQLite) khi cần debug.
```

**Vì sao thiết kế "ON Ollama"?** Vì mục tiêu của e2e là kiểm tra **cả chuỗi thật hoạt động đúng không** — bao gồm cả những thứ unit test không chạm tới được: UI có hiển thị đúng không, F5 có mất dữ liệu không, nút bấm có đúng vị trí không. Những lỗi này chỉ lộ ra khi chạy full-stack thật.

---

## 5. File nào tương ứng với gì

| File | Loại | Ollama | Ghi chú |
|---|---|---|---|
| `tests/conftest.py` | Hạ tầng chung | — | Chỉ thêm project root vào `sys.path`, không chứa test |
| `tests/unit/test_memory_store.py` | Unit | OFF | Dedup, conflict, decay, cap, tombstone |
| `tests/unit/test_dream.py` | Unit | OFF (mock `ollama.chat`) | Luồng consolidation |
| `tests/unit/test_router.py` | Unit | OFF (mock `ollama.chat`) | Intent routing, chặn nhãn "bịa" |
| `tests/unit/test_tool_dispatcher.py` | Unit | OFF | Trộn 4 nguồn context |
| `tests/e2e/conftest.py` | Hạ tầng chung | — | Fixture đăng nhập app dùng chung |
| `tests/e2e/test_chat.py` | E2E | **ON** | Chat, đính kèm ảnh/file, F5 không mất data |
| `tests/e2e/test_memory_panel.py` | E2E | **ON** | Thêm/sửa/xóa ký ức qua Management Panel |
| `ZERO_TEST_UNIT.bat` | Launcher | — | Menu chọn chạy unit test |
| `ZERO_TEST_E2E.bat` | Launcher | Tự mở app | Menu chọn chạy e2e test |

---

## 6. Cách chạy (tóm tắt)

```bash
# Unit — không cần chuẩn bị gì, chạy ngay
ZERO_TEST_UNIT.bat

# E2E — .bat tự động: mở app ở chế độ test (data_test/) → chờ sẵn sàng → hiện menu chọn test
ZERO_TEST_E2E.bat
```

Sau khi dùng xong e2e, xóa `data_test/` nếu không cần giữ lại để debug nữa.

---

*Tài liệu này mô tả đúng trạng thái hệ thống test tại thời điểm viết. Nếu thêm file test mới vào `tests/unit/` hoặc `tests/e2e/`, nhớ cập nhật lại bảng ở mục 5.*
