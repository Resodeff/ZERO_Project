import ollama
from brain.model_config import get_chat_model_id, get_vision_model_id
from PIL import Image
import io
import traceback

def normalize_image(image_bytes):
    img = Image.open(io.BytesIO(image_bytes))
    if img.mode not in ("RGB", "RGBA"):
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()

def analyze_image(image_bytes, user_prompt):
	try:
		image_bytes = normalize_image(image_bytes)
		vision_response = ollama.chat(
			model = get_vision_model_id(),
			messages = [
				{
				'role' : 'user',
				'content': "Describe this image in detail",
				'images': [image_bytes]
				}
			]
		)
		description = vision_response['message']['content']

		final_response = ollama.chat(
			model = get_chat_model_id(),
			messages = [
				{
					'role': 'system',
					'content': "Bạn là Aley, hãy trả lời câu hỏi của người dùng dựa trên mô tả hình ảnh được cung cấp. Trả lời bằng tiếng Việt tự nhiên, thân thiện."

				},
				{
					'role': 'user',
					'content': f"Mô tả hình ảnh: {description}\n\nCâu hỏi của tôi: {user_prompt}"
				}
			]
		)

		return final_response['message']['content']
	except Exception as e:
		traceback.print_exc()
		return f"Xin lỗi, Aley bị hoa mắt rồi: {str(e)}"