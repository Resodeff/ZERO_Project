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

def render_document_uploader(vector_db):
    st.sidebar.header("📂 Nạp kiến thức")
    uploaded_file = st.sidebar.file_uploader("Chọn file PDF or TXT", type=["pdf", "txt"])

    if uploaded_file is not None:
        if st.sidebar.button("Học tài liệu này"):
            with st.spinner("Đang đọc và ghi nhớ..."):
                temp_path = f"./temp_{uploaded_file.name}"
                with open(temp_path, "wb") as f:
                    f.write(uploaded_file.getbuffer())

                try:
                    num_chunks = save_to_memory(vector_db, temp_path)
                    st.sidebar.success(f"Đã học xong! Tách thành {num_chunks} mảnh ký ức")
                except ValueError:
                    st.sidebar.caption("Aley không đọc được file này, bạn gửi file PDF nhé!")
                except Exception as e:
                    st.sidebar.error(f"Lỗi: {e}")
                finally:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)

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

def render_image_uploader():
    st.sidebar.markdown("---")
    st.sidebar.header("📷 Gửi ảnh")
    uploaded_image = st.sidebar.file_uploader("Chọn ảnh...", type=["jpg", "jpeg", "png"])

    if uploaded_image:
        st.sidebar.image(uploaded_image, caption="Ảnh bạn gửi", use_container_width=True)

    return uploaded_image

def render_sidebar(selected_model: str, vector_db):
    render_model_status(selected_model)
    render_db_status(vector_db)
    render_document_uploader(vector_db)
    audio_input = render_mic_recorder()
    uploaded_image = render_image_uploader()
    return audio_input, uploaded_image