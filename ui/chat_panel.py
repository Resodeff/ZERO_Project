import langchain_core.prompt import ChatPromptTemplate
import langchain_core.outputParsers import StrOutputParser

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

chain = llm | prompt | StrOutputParser()