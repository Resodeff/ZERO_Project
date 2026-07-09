from duckduckgo_search import DDGS
import requests
import xml.etree.ElementTree as ET
import logging
from langchain_core.tools import tool

def weather_search(location: str) -> str:
    logging.info(f"Checking weather for: {location}")
    query = f"dự báo thời tiết {location} hôm nay"
    try:
        results = []
        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=2):
                results.append(r['body'])
        return f"Thông tin thời tiết tìm được cho {location}:\n" + "\n".join(results)
    except Exception as e:
        return f"Lỗi lấy thời tiết: {e}"

@tool
def search_internet(query: str) -> str:
    """
    SỬ DỤNG CÔNG CỤ NÀY KHI người dùng hỏi về: tin tức chung, sự kiện hiện tại, nhân vật, kiến thức tổng hợp, hoặc các thông tin không thuộc mảng tài chính.
    Đầu vào (query) là từ khóa tìm kiếm (ví dụ: "tin tức công nghệ hôm nay", "Hôm nay có gì mới").
    """
    logging.info(f"Searching the internet for: {query}")
    try:
        results = []
        with DDGS() as ddgs:
            ddgs_gen = ddgs.text(query, max_results=3)
            for r in ddgs_gen:
                results.append(f"Tiêu đề: {r['title']}\nNội dung: {r['body']}\nLink: {r['href']}")
        if not results:
            return "Không tìm thấy thông tin nào trên mạng."
        return "\n\n--\n\n".join(results)

    except Exception as e:
        return f"Lỗi khi tìm kiếm: {e}"

list_search_tools = {
    "weather_search": weather_search,
}


