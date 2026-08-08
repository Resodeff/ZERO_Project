import json
import ollama
from brain.model_config import get_chat_model_id
from brain.memory_store import (
    get_pending_episodic,
    mark_episodic_consolidated,
    save_semantic_memory,
    upsert_profile_fact,
)

DREAM_SYSTEM_PROMPT = """
    You are Aley's background memory-consolidation process, nicknamed "Dream".
    You will be given a list of raw conversation snippets (episodic memories) collected
    since the last consolidation run. Your job is to extract durable, general knowledge
    worth remembering long-term: user preferences, personal info, goals, commitments,
    and notable events. Do NOT restate trivial small talk or one-off logistics.

    Respond ONLY with a valid JSON object, no markdown, no explanation, matching this schema:
    {
    "semantic_facts": [
        {"content": "...", "confidence": 0.0-1.0, "scope": "general|ca_nhan|cong_viec|tam_thoi"}
    ],
    "profile_updates": [
        {"key": "...", "value": "...", "category": "so_thich|thong_tin_ca_nhan|muc_tieu|cam_ket", "confidence": 0.0-1.0, "scope": "general|ca_nhan|cong_viec|tam_thoi"}
    ]
    }
    If there is nothing worth remembering, return empty lists for both fields.
"""

def run_dream_consolidation(limit: int = 50) -> dict:
    """
    Gom episodic memory chưa consolidate, dùng LLM để rút thành semantic memory
    + cập nhật user profile. Tôn trọng tombstone (được xử lý bên trong
    save_semantic_memory / upsert_profile_fact) — nội dung đã bị Hard Forget
    sẽ không bao giờ được tái tạo lại qua đường này.
    """
    pending = get_pending_episodic(limit=limit)
    if not pending:
        return {"status": "skipped", "reason": "không có episodic memory nào đang chờ"}

    conversation_block = "\n".join(f"- {p['content']}" for p in pending)

    try:
        response = ollama.chat(
            model=get_chat_model_id(),
            messages=[
                {"role": "system", "content": DREAM_SYSTEM_PROMPT},
                {"role": "user", "content": conversation_block},
            ],
            format="json",
            options={"temperature": 0.2},
        )
        raw = response["message"]["content"].strip()
        parsed = json.loads(raw)
    except (json.JSONDecodeError, KeyError, TypeError) as e:
        print(f"⚠️ Dream: LLM trả JSON không hợp lệ -> hủy lượt consolidate này. Lỗi: {e}")
        return {"status": "error", "error": str(e)}
    except Exception as e:
        print(f"⚠️ Dream consolidation thất bại: {e}")
        return {"status": "error", "error": str(e)}

    episodic_ids = [p["id"] for p in pending]
    saved_semantic = 0
    saved_profile = 0

    for fact in parsed.get("semantic_facts", []):
        content = str(fact.get("content", "")).strip()
        if not content:
            continue
        result = save_semantic_memory(
            content=content,
            confidence=float(fact.get("confidence", 0.7)),
            scope=str(fact.get("scope", "general")),
            derived_from=episodic_ids,
        )
        if result is not None:
            saved_semantic += 1

    for update in parsed.get("profile_updates", []):
        key = str(update.get("key", "")).strip()
        value = str(update.get("value", "")).strip()
        if not key or not value:
            continue
        upsert_profile_fact(
            key=key,
            value=value,
            category=str(update.get("category", "khac")),
            confidence=float(update.get("confidence", 0.7)),
            scope=str(update.get("scope", "general")),
        )
        saved_profile += 1

    #Dù rút được 0 fact (không có gì đáng nhớ), vẫn đánh dấu đã xử lý để không lặp lại vô hạn cùng 1 lô episodic memory ở lần Dream kế tiếp.
    mark_episodic_consolidated(episodic_ids)

    print(
        f"🌙 Dream hoàn tất: {saved_semantic} semantic memory mới, "
        f"{saved_profile} profile update, {len(episodic_ids)} episodic đã consolidate."
    )
    return {
        "status": "done",
        "semantic_saved": saved_semantic,
        "profile_updated": saved_profile,
        "episodic_consolidated": len(episodic_ids),
    }