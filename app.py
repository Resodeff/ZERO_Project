import uuid
import asyncio
import tempfile
import debug_zero
import streamlit as st
import os
import io
import speech_recognition as sr
import time
import json
from gtts import gTTS
import cProfile
import pstats
import logging

logger = debug_zero.logger

from utils_profile import profile_code
from db_helper import init_chroma_vector_db

from streamlit_mic_recorder import mic_recorder
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langdetect import detect
from langchain_core.globals import set_debug
set_debug(False)

from brain.hands import execute_action
from brain.router import classify_intent
from brain.tools import list_search_tools, search_internet
from brain.vision import analyze_image
from brain.core import load_brain, OllamaStartupError, OLLAMA_STARTUP_HINT_VI
from brain.app_secrets import require_app_password
from brain.personality import computer
from brain.memory import load_document_vector_store, save_to_memory, search_documents
from brain.chat_history import (
    append_chat_exchange,
    get_recent_chat_block,
    trim_streamlit_messages,
    load_ui_messages,
)
from brain.speeach import speech_to_text, text_to_speech
from brain.model_config import get_chat_model_id
from brain.tools_search import list_searches

selected_model = get_chat_model_id()
vector_db = init_chroma_vector_db()

@st.cache_resource
def get_model(model_name):
    return load_brain(model_name)

def get_document_vector_store():
    return vector_db

#KHỞI TẠO BỘ NHỚ 
if "current_audio_bytes" not in st.session_state:
    st.session_state.current_audio_bytes = None
if "last_tts_text" not in st.session_state:
    st.session_state.last_tts_text = ""

with st.sidebar:
    st.info(f"Model đang chạy: **{selected_model}**")

st.set_page_config(page_title="ZERO - Ai Companion", page_icon="✨")
st.title("ZERO ✨")

with st.sidebar:
    st.header("⚙️ Hệ thống")
    
    if vector_db is not None:
        st.success("🟢 Cơ sở dữ liệu: SẴN SÀNG")
    else:
        st.sidebar.error("🔴 Cơ sở dữ liệu: ĐANG KẾT NỐI...")

try:
    _APP_PASSWORD = require_app_password()
except RuntimeError as err:
    st.error(str(err))
    st.stop()

def check_passsword():
    if "password_correct" not in st.session_state:
        st.session_state.password_correct = False
    if st.session_state.password_correct:
        return True
    st.text_input(
        "Enter password",
        type = "password",
        key = "password_input",
        on_change = password_entered
    )
    return False

def password_entered():
    if st.session_state["password_input"] == _APP_PASSWORD:
        st.session_state.password_correct = True
        del st.session_state["password_input"]
    else:
        st.session_state.password_correct = False
        st.error("Wrong! please enter password again...")

if not check_passsword():
    st.stop()

with st.sidebar:
    st.header("📂 Nạp kiến thức")
    uploaded_file = st.file_uploader("Chọn file PDF or TXT", type = ["pdf", "txt"])

    if uploaded_file is not None:
        if st.button("Học tài liệu này"):
            with st.spinner("Đang đọc và ghi nhớ..."):
                temp_path = f"./temp_{uploaded_file.name}"
                with open(temp_path, "wb") as f:
                    f.write(uploaded_file.getbuffer())

                try:
                    db = get_document_vector_store()
                    num_chunks = save_to_memory(db, temp_path)
                    st.success(f"Đã học xong! Tách thành {num_chunks} mảnh ký ức")
                except ValueError:
                    st.caption(f"Aley không đọc được file này, bạn gửi file PDF nhé!")
                except Exception as e:
                    st.error(f"Lỗi: {e}")
                finally:
                    if os.path.exists(temp_path):
                        os.remove(temp_path)

    st.markdown("---")
    st.header("🎤 Nói chuyện")
    audio_input = mic_recorder(
        start_prompt = "Bấm để nói",
        stop_prompt = "Bấm để dừng",
        just_once = True,
        key = 'recorder',
        format = "wav"
    )
    st.markdown("---")
    st.header("📷 Gửi ảnh")
    uploaded_image = st.file_uploader("Chọn ảnh...", type=['jpg', 'jpeg', 'png'])

    if uploaded_image:
        st.image(uploaded_image, caption="Ảnh bạn gửi", use_container_width=True)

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
    db_message = load_ui_messages()
    if db_message:
        st.session_state.messages = db_message
    else:
        st.session_state.messages = [
            {"role": "assistant", "content": "Chào bạn, mình là Aley. Chúc bạn một ngày tốt lành"}
        ]

st.session_state.messages = trim_streamlit_messages(st.session_state.messages)

for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.write(msg["content"])

@profile_code
def process_ai_response(user_final_input, uploaded_image):
    final_answer = ""

    if uploaded_image:
        with st.chat_message("assistant"):
            with st.spinner("Aley đang nhìn ảnh..."):
                image_bytes = uploaded_image.getvalue()
                response = analyze_image(image_bytes, user_final_input)
                st.write(response)
                final_answer = response
    else:
        with st.chat_message("assistant"):
            with st.spinner("Aley đang suy nghĩ..."):
                intent = classify_intent(user_final_input)

            if "ACTION" in intent:
                st.caption("Quyết định hành động")
                with st.spinner("Đang thao tác..."):
                    action_result = execute_action(user_final_input)
                    st.write(action_result)
                    final_answer = action_result
            else:
                context_str = ""
                source_note = ""

                if "WEB" in intent:
                    st.caption("🌐 Quyết định: Tìm kiếm Internet")
                elif "MEMORY" in intent:
                    st.caption("🧠 Quyết định: Tra cứu ký ức/Tài liệu")
                else:
                    st.caption("💬 Quyết định: Trò chuyện logic")

                with st.spinner("Đang thực hiện..."):
                    if "WEB" in intent:
                        
                        is_weather_query = any(
                            kw in user_final_input.lower()
                            for kw in ["thời tiết", "nhiệt độ", "mưa", "nắng", "weather"]
                        )

                        if is_weather_query:
                            try:
                                result = list_search_tools["weather_search"](user_final_input)
                                context_str = result
                                source_note = "\n\n(Tìm thấy từ dự báo thời tiết)"
                            except Exception as e:
                                context_str = f"Lỗi khi tìm thời tiết: {e}"
                        else:
                            try:
                                context_str = search_internet.invoke(user_final_input)
                                source_note = "\n\n(Tìm thấy từ Internet)"
                            except Exception as e:
                                context_str = f"Lỗi khi tìm kiếm: {e}"
                        
                    elif intent == "MEMORY":
                        vs = get_document_vector_store()
                        past_docs = search_documents(vs, user_final_input)
                        chat_block = get_recent_chat_block()
                        parts = []
                        if past_docs:
                            parts.append("[Tài liệu đã học]\n" + "\n\n".join(past_docs))
                        if chat_block.strip():
                            parts.append("[Hội thoại gần đây]\n" + chat_block)
                        if parts:
                            context_str = "\n\n---\n\n".join(parts)
                            source_note = "\n\n(Trích xuất từ tài liệu và/hoặc hội thoại gần đây)"
                        else:
                            context_str = "Không tìm thấy trong bộ nhớ tài liệu hoặc lịch sử chat gần đây."
                    else:
                        st.caption("Quyết định: Trò chuyện")
                        chat_block = get_recent_chat_block()
                        if chat_block.strip():
                            context_str = f"[Lịch sử cuộc hội thoại vừa diễn ra]:\n{chat_block}"
                        else:
                            context_str = "Đây là lượt trò chuyện đầu tiên. Hãy chào hỏi người dùng."
                        source_note = ""

                with st.spinner("Đang soạn câu trả lời..."):
                    response_placeholder = st.empty()
                    full_response = ""
                    chunks = chain.stream({
                        "system_prompt": computer,
                        "context": context_str,
                        "input": user_final_input
                    })

                    for chunk in chunks:
                        full_response += chunk
                        response_placeholder.markdown(full_response + "")

                    final_answer = full_response + source_note
                    response_placeholder.markdown(final_answer)

    if final_answer:
        st.session_state.messages.append({"role": "assistant", "content": final_answer})
        st.session_state.messages = trim_streamlit_messages(st.session_state.messages)
        append_chat_exchange(user_final_input, final_answer)
        
        # CẬP NHẬT LẠI KÝ ỨC PHÁT ÂM NGAY KHI CÓ CÂU TRẢ LỜI MỚI
        st.session_state.last_tts_text = final_answer
        st.session_state.current_audio_bytes = None
        st.rerun()
        
user_final_input = None

if user_input := st.chat_input("Trò chuyện với Aley..."):
    user_final_input = user_input
    st.session_state.messages.append({"role": "user", "content": user_final_input})
    st.rerun()

if audio_input and audio_input['bytes']:
    speech_text = speech_to_text(audio_input['bytes'])
    if speech_text:
        user_final_input = speech_text
        st.session_state.messages.append({"role": "user", "content": user_final_input})
        st.rerun()

if st.session_state.messages[-1]["role"] == "user":
    process_ai_response(st.session_state.messages[-1]["content"], uploaded_image)

#KHU VỰC ĐIỀU KHIỂN ÂM THANH TOÀN CỤC
if st.session_state.last_tts_text:
    st.markdown("---")
    col1, col2 = st.columns([1, 3])
    
    with col1:
        if st.button("🔊 phát âm thanh", key="global_play_tts_btn"):
            with st.spinner("Đang chuẩn bị..."):
                #Gọi hàm text_to_speech hứng mảng bytes sạch từ file speech.py phiên bản mới
                audio_res = text_to_speech(st.session_state.last_tts_text)
                if audio_res:
                    st.session_state.current_audio_bytes = audio_res
                    st.rerun()
                else:
                    st.error("Không lấy được dữ liệu âm thanh.")

    with col2:
        if st.session_state.current_audio_bytes is not None:
            st.audio(st.session_state.current_audio_bytes, format="audio/mp3", autoplay=True)
            
            #Nút dọn dẹp bộ phát nhạc khi không cần thiết
            if st.button("🔇 Tắt", key="clear_audio_cache_btn"):
                st.session_state.current_audio_bytes = None
                st.rerun()