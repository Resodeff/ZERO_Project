import base64
import os
import debug_zero
import streamlit as st
import logging

logger = debug_zero.logger

from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.globals import set_debug
set_debug(False)

from db_helper import init_chroma_vector_db
from brain.core import load_brain, OllamaStartupError, OLLAMA_STARTUP_HINT_VI
from brain.app_secrets import require_app_password
from brain.chat_history import trim_streamlit_messages, load_ui_messages
from brain.memory import save_to_memory
from brain.speeach import speech_to_text
from brain.model_config import get_chat_model_id

from ui.sidebar import render_sidebar
from ui.audio_panel import render_tts_controls
from orchestrator.conversation_flow import process_ai_response

st.set_page_config(page_title="ZERO - Ai Companion", page_icon="✨")
st.title("ZERO ✨")

selected_model = get_chat_model_id()
vector_db = init_chroma_vector_db()

if "current_audio_bytes" not in st.session_state:
    st.session_state.current_audio_bytes = None
if "last_tts_text" not in st.session_state:
    st.session_state.last_tts_text = ""

try:
    _APP_PASSWORD = require_app_password()
except RuntimeError as err:
    st.error(str(err))
    st.stop()

def check_password():
    if "password_correct" not in st.session_state:
        st.session_state.password_correct = False
    if st.session_state.password_correct:
        return True
    st.text_input(
        "Enter password",
        type="password",
        key="password_input",
        on_change=_password_entered,
    )
    return False

def _password_entered():
    if st.session_state["password_input"] == _APP_PASSWORD:
        st.session_state.password_correct = True
        del st.session_state["password_input"]
    else:
        st.session_state.password_correct = False
        st.error("Wrong! please enter password again...")

if not check_password():
    st.stop()

audio_input = render_sidebar(selected_model, vector_db)

@st.cache_resource
def get_model(model_name):
    return load_brain(model_name)

try:
    llm = get_model(selected_model)
except OllamaStartupError as err:
    st.error(OLLAMA_STARTUP_HINT_VI)
    st.caption(f"Chi tiết: {err}")
    st.stop()
except Exception:
    logging.exception("Khởi tạo LLM (Ollama/LangChain) thất bại")
    st.error(OLLAMA_STARTUP_HINT_VI)
    st.stop()

prompt = ChatPromptTemplate.from_messages([
    (
        "system",
        """{system_prompt}
        STRICT CONSTRAINTS FOR RETRIEVAL-AUGMENTED GENERATION (RAG OVERRIDE):
        1. USE ONLY the information provided in the 'Supporting context' (Context) below to formulate your answer. Do not extrapolate, assume, or use external knowledge.
        2. If the context does not contain the answer, you MUST reply exactly: "Xin lỗi, hiện tại Aley chưa lấy được thông tin này."
        3. Keep the response highly concise, MAXIMUM 3 SENTENCES. Always end the answer with the exact phrase: "Cảm ơn bạn đã đặt câu hỏi!".
        4. LANGUAGE OVERRIDE: You MUST ALWAYS REPLY IN VIETNAMESE, regardless of the language used in the Context or the User's Input, EXCEPT WHEN the user explicitly commands you to translate a text into another language. In translation scenarios, prioritize the requested target language.
        """
    ),
    (
        "user",
        """Retrieved Context:
        --------------------- 
        {context}
        ---------------------
        User Question: {input}
        Concise Vietnamese Answer:
        """
    )
])

chain = prompt | llm | StrOutputParser()

if "messages" not in st.session_state:
    db_messages = load_ui_messages()
    st.session_state.messages = db_messages or [
        {"role": "assistant", "content": "Chào bạn, mình là Aley. Chúc bạn một ngày tốt lành"}
    ]

st.session_state.messages = trim_streamlit_messages(st.session_state.messages)

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        if msg.get("image_b64"):
            st.image(base64.b64decode(msg["image_b64"]))
        if msg.get("image_paths"):
            existing_paths = [p for p in msg["image_paths"] if os.path.exists(p)]
            if existing_paths:
                cols = st.columns(min(len(existing_paths), 4))
                for i, p in enumerate(existing_paths):
                    with cols[i % 4]:
                        st.image(p, width=150)
            if len(existing_paths) < len(msg["image_paths"]):
                st.caption("⚠️ Một số ảnh đính kèm đã bị xóa khỏi album, không thể hiển thị lại.")
        st.write(msg["content"])

prompt_data = st.chat_input(
    "Trò chuyện với Aley, hoặc đính kèm file/hình ảnh...",
    accept_file=True,
    file_type=["jpg", "jpeg", "png", "txt", "pdf"],
)

if prompt_data:
    user_text = (prompt_data.text or "").strip()
    attached_files = prompt_data["files"] if prompt_data["files"] else []

    image_b64 = None
    doc_notices = []

    for f in attached_files:
        ext = f.name.rsplit(".", 1)[-1].lower() if "." in f.name else ""

        if ext in ("jpg", "jpeg", "png"):
            if image_b64 is None:
                image_bytes = f.getvalue()
                image_b64 = base64.b64encode(image_bytes).decode("utf-8")

        elif ext in ("pdf", "txt"):
            temp_path = f"./temp_{f.name}"
            with open(temp_path, "wb") as out:
                out.write(f.getbuffer())
            try:
                num_chunks = save_to_memory(vector_db, temp_path)
                doc_notices.append(
                    f"Đã học xong **{f.name}**! Tách thành {num_chunks} mảnh ký ức."
                )
            except ValueError:
                doc_notices.append(
                    f"Aley không đọc được file **{f.name}**, bạn gửi file PDF hoặc TXT nhé!"
                )
            except Exception as e:
                doc_notices.append(f"Lỗi khi học file **{f.name}**: {e}")
            finally:
                if os.path.exists(temp_path):
                    os.remove(temp_path)

    if not user_text and image_b64:
        user_text = "Hãy mô tả và nhận xét về bức ảnh này giúp tôi"

    if doc_notices:
        st.session_state.messages.append(
            {"role": "assistant", "content": "\n\n".join(doc_notices)}
        )

    if user_text or image_b64:
        new_msg = {"role": "user", "content": user_text}
        if image_b64:
            new_msg["image_b64"] = image_b64
        st.session_state.messages.append(new_msg)

    st.rerun()

if audio_input and audio_input["bytes"]:
    speech_text = speech_to_text(audio_input["bytes"])
    if speech_text:
        st.session_state.messages.append({"role": "user", "content": speech_text})
        st.rerun()

if st.session_state.messages[-1]["role"] == "user":
    last_msg = st.session_state.messages[-1]
    image_bytes = (
        base64.b64decode(last_msg["image_b64"]) if last_msg.get("image_b64") else None
    )
    process_ai_response(
        last_msg["content"],
        image_bytes,
        chain,
        vector_db,
    )

render_tts_controls()