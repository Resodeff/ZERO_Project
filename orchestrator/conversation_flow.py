import base64
import os
import streamlit as st
import logging
from brain.hands import execute_action
from brain.router import classify_intent
from brain.vision import analyze_image
from brain.personality import computer
from brain.chat_history import append_chat_exchange, trim_streamlit_messages
from brain.memory_store import touch_activity, should_run_dream, log_episodic, save_person_photo
from brain.person_tagging import detect_photo_tag
from brain.dream import run_dream_consolidation
from brain.tool_dispatcher import (
    dispatch_web_search,
    dispatch_memory_search,
    dispatch_chat_context,
    is_document_query,
)
from utils_profile import profile_code

def _handle_image(user_input: str, image_bytes: bytes) -> str:
    with st.spinner("Aley đang nhìn ảnh..."):
        response = analyze_image(image_bytes, user_input)

        # Nếu user tag rõ ràng ("đây là ảnh của ABC"), lưu ảnh vào album
        # của người đó để lần sau hỏi lại ("ABC đẹp không") có thể nhận ra.
        tag_name = detect_photo_tag(user_input)
        if tag_name:
            save_person_photo(
                display_name=tag_name,
                image_bytes=image_bytes,
                source_ref="chat_tag",
            )
            response += f"\n\n📸 Aley đã lưu ảnh này vào album của **{tag_name}** rồi nhé."

        st.write(response)
        return response

def _handle_action(user_input: str) -> str:
    st.caption("Quyết định hành động")
    with st.spinner("Đang thao tác..."):
        result = execute_action(user_input)
        st.write(result)
        return result

def _resolve_intent(user_input: str) -> str:
    """
    Lớp 1 (keyword, nhanh & chắc chắn) chạy trước, chỉ khi không khớp
    mới rơi xuống Lớp 2 (LLM router, xử lý phần mơ hồ).
    Xem thêm: is_document_query trong tool_dispatcher.
    """
    if is_document_query(user_input):
        return "MEMORY"
    return classify_intent(user_input)

def _resolve_context(intent: str, user_input: str, vector_db) -> tuple[str, str, list[str]]:
    if "WEB" in intent:
        st.caption("🌐 Quyết định: Tìm kiếm Internet")
        with st.spinner("Đang tìm kiếm..."):
            return dispatch_web_search(user_input)

    if intent == "MEMORY":
        st.caption("🧠 Quyết định: Tra cứu ký ức/Tài liệu")
        with st.spinner("Đang tra cứu tài liệu..."):
            return dispatch_memory_search(vector_db, user_input)

    st.caption("💬 Quyết định: Trò chuyện logic")
    return dispatch_chat_context()

def _generate_answer(chain, user_input: str, context_str: str, source_note: str) -> str:
    response_placeholder = st.empty()
    full_response = ""

    chunks = chain.stream({
        "system_prompt": computer,
        "context": context_str,
        "input": user_input,
    })

    for chunk in chunks:
        full_response += chunk
        response_placeholder.markdown(full_response + "")

    final_answer = full_response + source_note
    response_placeholder.markdown(final_answer)
    return final_answer

def _finalize(user_input: str, final_answer: str, image_b64: str | None = None, assistant_image_paths: list[str] | None = None):
    if not final_answer:
        return

    new_msg = {"role": "assistant", "content": final_answer}
    if assistant_image_paths:
        new_msg["image_paths"] = assistant_image_paths
    st.session_state.messages.append(new_msg)
    st.session_state.messages = trim_streamlit_messages(st.session_state.messages)
    append_chat_exchange(user_input, final_answer, image_b64=image_b64, assistant_image_paths=assistant_image_paths)

    log_episodic(f"User: {user_input}\nAley: {final_answer}")

    st.session_state.last_tts_text = final_answer
    st.session_state.current_audio_bytes = None
    st.rerun()

def _display_photo_grid(photo_paths: list[str], thumb_width: int = 150, max_columns: int = 4) -> None:
    """Hiển thị nhiều ảnh dạng LƯỚI THUMBNAIL THU NHỎ (không phải 1 ảnh/dòng
    full-size, tránh chiếm hết màn hình khi trả về cả album). Tự bỏ qua ảnh
    nào file đã bị xóa (không crash)."""
    existing = [p for p in photo_paths if os.path.exists(p)]
    if not existing:
        return
    cols = st.columns(min(len(existing), max_columns))
    for i, path in enumerate(existing):
        with cols[i % max_columns]:
            st.image(path, width=thumb_width)

def _maybe_run_dream():
    """
    Kiểm tra xem user có vừa AFK xong không (dựa trên mốc hoạt động trước đó).
    Nếu có, chạy Dream TRƯỚC KHI xử lý câu hỏi mới, để ký ức được tổng hợp
    lại từ những gì đã tích lũy trong lúc "rảnh rỗi".
    """
    if should_run_dream():
        with st.spinner("🌙 Aley đang sắp xếp lại ký ức..."):
            result = run_dream_consolidation()
            logging.info(f"Dream consolidation: {result}")
    touch_activity()

@profile_code
def process_ai_response(user_input: str, image_bytes, chain, vector_db):
    """
    image_bytes: bytes thô của ảnh gắn với ĐÚNG lượt hỏi hiện tại
    (lấy từ tin nhắn cuối trong st.session_state.messages), hoặc None
    nếu lượt hỏi này không kèm ảnh. Không còn phụ thuộc vào 1 biến
    "uploaded_image" nổi dùng chung cho mọi câu hỏi như trước.
    """
    
    _maybe_run_dream()

    with st.chat_message("assistant"):
        if image_bytes:
            final_answer = _handle_image(user_input, image_bytes)
            photo_paths: list[str] = []
        else:
            with st.spinner("Aley đang suy nghĩ..."):
                intent = _resolve_intent(user_input)

            if "ACTION" in intent:
                final_answer = _handle_action(user_input)
                photo_paths = []
            else:
                with st.spinner("Đang thực hiện..."):
                    context_str, source_note, photo_paths = _resolve_context(intent, user_input, vector_db)

                with st.spinner("Đang soạn câu trả lời..."):
                    final_answer = _generate_answer(chain, user_input, context_str, source_note)

                # Nếu tìm thấy ảnh của người được nhắc tới, hiển thị NGAY kèm
                # câu trả lời — dạng lưới thumbnail thu nhỏ (không phải 1 ảnh
                # full-size/1 trang), phù hợp cả khi trả về cả album nhiều ảnh.
                _display_photo_grid(photo_paths)

    logging.info(f"Input: {user_input}")
    logging.info(f"Output: {final_answer}")
    image_b64 = base64.b64encode(image_bytes).decode("utf-8") if image_bytes else None
    _finalize(user_input, final_answer, image_b64=image_b64, assistant_image_paths=photo_paths)