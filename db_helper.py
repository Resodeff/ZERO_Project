import streamlit as st
from langchain_community.vectorstores import Chroma
from langchain_community.embeddings import OllamaEmbeddings
import time
import os

@st.cache_resource
def get_embeddings_model():
    return OllamaEmbeddings(model="nomic-embed-text")

@st.cache_resource
def init_chroma_vector_db():
    start_time = time.time()
    
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    db_path = os.path.join(BASE_DIR, "data", "chroma_db")

    os.makedirs(db_path, exist_ok=True)
    embeddings_model = get_embeddings_model()
    
    vector_db = Chroma(
        persist_directory=db_path,
        embedding_function=embeddings_model,
        collection_name="Aley_documents"
    )
    
    end_time = time.time()
    print(f"[ChromaDB] Đã nạp xong LangChain VectorStore dưới nền trong {end_time - start_time:.2f} giây!")
    return vector_db