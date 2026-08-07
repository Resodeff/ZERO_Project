import os
import streamlit as st
from streamlit_mic_recorder import mic_recorder
from brain.memory import save_to_memory

def render_model_status(selected_model: str):
    st.sidebar.info(f"Model đang chạy: **{selected_model}**")

def render_db_status(vector_db):
    st.sidebar.header("⚙️ Hệ thống")
    if vector_db is not None:
        st.sidebar.success("🟢 Cơ sở dữ liệu: SẴN SÀNG")
    else:
        st.sidebar.error("🔴 Cơ sở dữ liệu: ĐANG KẾT NỐI...")

def render_mic_recorder():
    st.sidebar.markdown("---")
    st.sidebar.header("🎤 Nói chuyện")
    return mic_recorder(
        start_prompt="Bấm để nói",
        stop_prompt="Bấm để dừng",
        just_once=True,
        key="recorder",
        format="wav",
    )

def render_sidebar(selected_model: str, vector_db):
    """
    Ghi chú: phần gửi ảnh/file đã CHUYỂN sang khung chat chính (st.chat_input
    với accept_file=True) trong app.py, để ảnh gắn đúng với từng lượt hỏi
    thay vì là 1 biến dùng chung dễ gây lẫn lộn giữa các lần hỏi khác nhau.
    """
    render_model_status(selected_model)
    render_db_status(vector_db)
    audio_input = render_mic_recorder()
    return audio_input