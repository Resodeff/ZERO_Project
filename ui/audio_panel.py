import streamlit as st
from brain.speeach import text_to_speech

def render_tts_controls():
    if not st.session_state.last_tts_text:
        return

    st.markdown("---")
    col1, col2 = st.columns([1, 3])

    with col1:
        if st.button("🔊 phát âm thanh", key="global_play_tts_btn"):
            with st.spinner("Đang chuẩn bị..."):
                audio_res = text_to_speech(st.session_state.last_tts_text)
                if audio_res:
                    st.session_state.current_audio_bytes = audio_res
                    st.rerun()
                else:
                    st.error("Không lấy được dữ liệu âm thanh.")

    with col2:
        if st.session_state.current_audio_bytes is not None:
            st.audio(st.session_state.current_audio_bytes, format="audio/mp3", autoplay=True)

            if st.button("🔇 Tắt", key="clear_audio_cache_btn"):
                st.session_state.current_audio_bytes = None
                st.rerun()