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

audio_input, uploaded_image = render_sidebar(selected_model, vector_db)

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
        st.write(msg["content"])

user_final_input = None

if user_input := st.chat_input("Trò chuyện với Aley..."):
    user_final_input = user_input
    st.session_state.messages.append({"role": "user", "content": user_final_input})
    st.rerun()

if audio_input and audio_input["bytes"]:
    speech_text = speech_to_text(audio_input["bytes"])
    if speech_text:
        user_final_input = speech_text
        st.session_state.messages.append({"role": "user", "content": user_final_input})
        st.rerun()

if st.session_state.messages[-1]["role"] == "user":
    process_ai_response(
        st.session_state.messages[-1]["content"],
        uploaded_image,
        chain,
        vector_db,
    )

render_tts_controls()