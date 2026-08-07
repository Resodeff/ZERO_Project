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
					'content': f"""{computer}
								YOU ARE ANSWERING BASED ON A TEXT DESCRIPTION OF AN IMAGE (you do not see the image directly):
								1. Use ONLY the content in the "Mô tả hình ảnh" (Image description) field of the user's message as your SOLE source of truth. Do not guess or add details that are not present in the description.
								2. If the description does not contain enough information to answer the question (e.g. asking about a specific count, text, or color the description doesn't mention), clearly say the description doesn't show that — DO NOT make anything up.
								3. ALWAYS reply in Vietnamese, unless the user explicitly asks you to translate into another language — in that case, prioritize the requested target language.
								4. Keep Aley's personality and tone as defined above. Answer naturally, don't just mechanically repeat the description back.
								"""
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