import sys
import os

try:
    __import__('pysqlite3')
    sys.modules['sqlite3'] = sys.modules.pop('pysqlite3')
except ImportError:
    pass

from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from db_helper import init_chroma_vector_db

_CANDIDATE_ENCODINGS = ["utf-8", "utf-8-sig", "cp1258", "cp1252", "utf-16", "latin-1"]

chunk_size = 1000
chunk_overlap = 200

def load_document_vector_store():
    return init_chroma_vector_db()

def _detect_text_encoding(file_path: str) -> str:
    with open(file_path, "rb") as f:
        raw = f.read()
    for enc in _CANDIDATE_ENCODINGS:
        try:
            raw.decode(enc)
            return enc
        except (UnicodeDecodeError, LookupError):
            continue
    return "latin-1"

def _is_real_pdf(file_path: str) -> bool:
    try:
        with open(file_path, "rb") as f:
            header = f.read(5)
        return header.startswith(b"%PDF-")
    except OSError:
        return False

def save_uploaded_document(vector_db, file_path: str) -> int:
    """Chunk + embed chỉ khi người dùng nạp file mới."""
    if _is_real_pdf(file_path):
        loader = PyPDFLoader(file_path)
    else:
        encoding = _detect_text_encoding(file_path)
        loader = TextLoader(file_path, encoding=encoding)

    documents = loader.load()

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap
    )

    chunks = text_splitter.split_documents(documents)
    vector_db.add_documents(chunks)
    return len(chunks)

#Dành cho đọc tài liệu (tóm tắt thông tin từ nhiều nguồn) [lọc dữ liệu không lấy trùng]
def search_documents(vector_db, query: str, k: int = 3):
    results = vector_db.max_marginal_relevance_search(query, k=k, fetch_k=3)
    return [doc.page_content for doc in results]

def load_memory():
    return load_document_vector_store()

def save_to_memory(vector_db, file_path: str) -> int:
    return save_uploaded_document(vector_db, file_path)

#Dành cho tìm ký ức liên quan [lấy trùng]
def search_memory(vector_db, query: str, k: int = 3):
    results = vector_db.similarity_search(query, k=k)
    return [doc.page_content for doc in results]