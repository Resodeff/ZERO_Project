import sqlite3
import time
import json
import hashlib
import os
import re
import unicodedata
from pathlib import Path
from typing import Any, List, Optional, Dict

# Cho phép test override qua biến môi trường ZERO_DATA_DIR để KHÔNG đụng vào
# dữ liệu thật khi chạy Playwright test (mặc định vẫn như cũ nếu không set).
_DATA_DIR = Path(os.getenv("ZERO_DATA_DIR", str(Path(__file__).resolve().parent.parent / "data")))
MEMORY_DB_PATH = _DATA_DIR / "long_term_memory.sqlite3"
PERSON_PHOTOS_DIR = _DATA_DIR / "person_photos"

# Nhàn rỗi >= ngưỡng này (giây) -> coi là user "vừa AFK xong", chạy Dream
# trước khi xử lý câu hỏi mới. Mặc định 15 phút, có thể chỉnh theo nhu cầu.
IDLE_THRESHOLD_SECONDS = 15 * 60

# Tổng số dòng tối đa trong episodic_memories. Khi vượt, ưu tiên xóa dòng ĐÃ
# consolidated trước (an toàn, nội dung đã được Dream rút ra rồi); chỉ đụng
# tới dòng CHƯA consolidated nếu vẫn vượt cap sau đó (kèm cảnh báo — dấu hiệu
# Dream không chạy đủ thường xuyên hoặc đang bị lỗi liên tục).
MAX_EPISODIC_MEMORIES = 500

def _connect() -> sqlite3.Connection:
    _DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(MEMORY_DB_PATH))
    _ensure_schema(conn)
    return conn

def _ensure_schema(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS episodic_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            source_ref TEXT,
            ts REAL NOT NULL,
            consolidated INTEGER NOT NULL DEFAULT 0
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS semantic_memories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            content TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            confidence REAL NOT NULL DEFAULT 0.7,
            scope TEXT NOT NULL DEFAULT 'general',
            derived_from TEXT,
            created_at REAL NOT NULL,
            last_reinforced_at REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
        )
        """
    )
    # Migration: DB cũ chưa có cột embedding (tạo trước khi có similarity search)
    semantic_cols = {row[1] for row in conn.execute("PRAGMA table_info(semantic_memories)").fetchall()}
    if "embedding" not in semantic_cols:
        conn.execute("ALTER TABLE semantic_memories ADD COLUMN embedding TEXT")
        conn.commit()
    # Migration: DB cũ chưa có cột reinforcement_count (tạo trước khi có dedup/reinforcement)
    if "reinforcement_count" not in semantic_cols:
        conn.execute("ALTER TABLE semantic_memories ADD COLUMN reinforcement_count INTEGER NOT NULL DEFAULT 1")
        conn.commit()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS user_profile (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            key TEXT NOT NULL,
            value TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'khac',
            confidence REAL NOT NULL DEFAULT 0.7,
            scope TEXT NOT NULL DEFAULT 'general',
            source_ref TEXT,
            updated_at REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tombstones (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            target_type TEXT NOT NULL,
            target_content_hash TEXT NOT NULL,
            reason TEXT,
            deleted_at REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS activity_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            last_activity_ts REAL NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS person_photos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_key TEXT NOT NULL,
            display_name TEXT NOT NULL,
            file_path TEXT NOT NULL,
            caption TEXT,
            source_ref TEXT,
            ts REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'active'
        )
        """
    )
    conn.commit()

def _content_hash(text: str) -> str:
    """Hash chuẩn hóa (lowercase + strip) để tombstone vẫn chặn được dù câu chữ hơi khác nhau."""
    return hashlib.sha256(text.strip().lower().encode("utf-8")).hexdigest()

def _embed_text(text: str) -> Optional[List[float]]:
    """
    Tính embedding cho 1 đoạn text, dùng chung model embedding với Chroma
    (nomic-embed-text qua db_helper.get_embeddings_model()).

    Import lazy (bên trong hàm) để phần CRUD thuần túy của module này vẫn
    test/chạy được độc lập mà không cần Streamlit/Ollama cài sẵn — chỉ khi
    thực sự cần tính embedding mới import.
    """
    try:
        from db_helper import get_embeddings_model
        model = get_embeddings_model()
        return model.embed_query(text)
    except Exception as e:
        print(f"⚠️ Không tính được embedding, ký ức vẫn được lưu nhưng sẽ không tìm được qua similarity search: {e}")
        return None

def _cosine_similarity(vec_a: List[float], vec_b: List[float]) -> float:
    import numpy as np
    a = np.array(vec_a, dtype=np.float32)
    b = np.array(vec_b, dtype=np.float32)
    norm_a = np.linalg.norm(a)
    norm_b = np.linalg.norm(b)
    if norm_a == 0 or norm_b == 0:
        return -1.0
    similarity = float(np.dot(a, b) / (norm_a * norm_b))
    return max(-1.0, min(1.0, similarity))

# ==================== EPISODIC ====================

def _trim_episodic_to_cap(conn: sqlite3.Connection, cap: Optional[int] = None) -> None:
    """
    Cắt bớt episodic_memories khi vượt cap. Ưu tiên xóa dòng ĐÃ CONSOLIDATED
    trước (an toàn — nội dung của chúng đã được Dream rút thành semantic/
    profile memory rồi, xóa raw log không mất thông tin gì thêm). Chỉ đụng
    tới dòng CHƯA consolidated (đang chờ Dream) nếu vẫn vượt cap sau khi đã
    xóa hết consolidated — kèm cảnh báo, vì đó là dấu hiệu Dream đang bị dồn
    ứ hoặc chạy lỗi liên tục, cần được người dùng chú ý.
    """
    if cap is None:
        cap = MAX_EPISODIC_MEMORIES  # đọc giá trị hiện tại, không "đóng băng" lúc định nghĩa hàm

    row = conn.execute("SELECT COUNT(*) FROM episodic_memories").fetchone()
    total = row[0] if row else 0
    if total <= cap:
        return
    to_drop = total - cap

    consolidated_row = conn.execute(
        "SELECT COUNT(*) FROM episodic_memories WHERE consolidated = 1"
    ).fetchone()
    consolidated_count = consolidated_row[0] if consolidated_row else 0
    drop_from_consolidated = min(to_drop, consolidated_count)

    if drop_from_consolidated > 0:
        conn.execute(
            """
            DELETE FROM episodic_memories WHERE id IN (
                SELECT id FROM episodic_memories WHERE consolidated = 1
                ORDER BY id ASC LIMIT ?
            )
            """,
            (drop_from_consolidated,),
        )
        conn.commit()

    remaining_to_drop = to_drop - drop_from_consolidated
    if remaining_to_drop > 0:
        print(
            f"⚠️ episodic_memories vượt cap ({cap}) ngay cả sau khi đã xóa hết dòng "
            f"đã consolidated -> buộc phải xóa {remaining_to_drop} dòng CHƯA được "
            f"Dream xử lý. Kiểm tra xem Dream có đang chạy lỗi liên tục không "
            f"(vd Ollama không phản hồi) — thông tin trong các dòng này sẽ mất "
            f"vĩnh viễn mà chưa kịp được tổng hợp."
        )
        conn.execute(
            """
            DELETE FROM episodic_memories WHERE id IN (
                SELECT id FROM episodic_memories WHERE consolidated = 0
                ORDER BY id ASC LIMIT ?
            )
            """,
            (remaining_to_drop,),
        )
        conn.commit()

def log_episodic(content: str, source_ref: Optional[str] = None) -> None:
    """Ghi 1 sự kiện/lượt hội thoại thô. Gọi ngay sau mỗi lượt trao đổi."""
    conn = _connect()
    try:
        conn.execute(
            "INSERT INTO episodic_memories (content, source_ref, ts, consolidated) VALUES (?, ?, ?, 0)",
            (content, source_ref, time.time()),
        )
        conn.commit()
        _trim_episodic_to_cap(conn)
    finally:
        conn.close()

def get_pending_episodic(limit: int = 50) -> List[Dict[str, Any]]:
    """Lấy các episodic memory CHƯA được Dream tổng hợp."""
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT id, content, source_ref, ts FROM episodic_memories
            WHERE consolidated = 0 ORDER BY id ASC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()
    return [{"id": r[0], "content": r[1], "source_ref": r[2], "ts": r[3]} for r in rows]

def mark_episodic_consolidated(ids: List[int]) -> None:
    if not ids:
        return
    conn = _connect()
    try:
        qmarks = ",".join("?" for _ in ids)
        conn.execute(
            f"UPDATE episodic_memories SET consolidated = 1 WHERE id IN ({qmarks})",
            ids,
        )
        conn.commit()
    finally:
        conn.close()

# ==================== TOMBSTONE CHECK ====================

def is_tombstoned(target_type: str, content: str) -> bool:
    """Kiểm tra xem nội dung này đã từng bị Hard Forget hay chưa, để Dream không tái tạo lại."""
    h = _content_hash(content)
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT 1 FROM tombstones WHERE target_type = ? AND target_content_hash = ? LIMIT 1",
            (target_type, h),
        ).fetchone()
    finally:
        conn.close()
    return row is not None

# ==================== SEMANTIC ====================

# Sau mỗi HALF_LIFE_DAYS ngày KHÔNG được củng cố lại, confidence hiệu lực
# giảm còn ~50% giá trị gốc (đường cong quên kiểu exponential decay).
CONFIDENCE_HALF_LIFE_DAYS = 30.0
# Confidence hiệu lực không bao giờ giảm dưới mức này — vẫn giữ 1 "dấu vết"
# tối thiểu thay vì biến mất hoàn toàn, để có thể được củng cố lại sau này.
CONFIDENCE_DECAY_FLOOR = 0.05

def _decayed_confidence(base_confidence: float, last_reinforced_at: float) -> float:
    """Tính confidence HIỆU LỰC tại thời điểm hiện tại, dựa trên số ngày đã trôi
    qua kể từ lần củng cố gần nhất. Không ghi đè giá trị gốc trong DB — đây chỉ
    là giá trị tính toán khi đọc (lazy), để giữ nguyên confidence gốc làm lịch sử."""
    days_since = max(0.0, (time.time() - last_reinforced_at) / 86400.0)
    decay_factor = 0.5 ** (days_since / CONFIDENCE_HALF_LIFE_DAYS)
    return max(CONFIDENCE_DECAY_FLOOR, base_confidence * decay_factor)

def manually_reinforce_semantic(target_id: int) -> bool:
    """Cho phép người dùng/admin xác nhận thủ công 'ký ức này vẫn đúng' qua
    Management Panel — reset lại mốc thời gian decay mà không cần chờ Dream
    tình cờ rút ra lại đúng fact này."""
    conn = _connect()
    try:
        cur = conn.execute(
            "UPDATE semantic_memories SET last_reinforced_at = ?, reinforcement_count = reinforcement_count + 1 WHERE id = ?",
            (time.time(), target_id),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
# Ngưỡng này CAO HƠN NHIỀU so với ngưỡng dùng cho truy vấn (0.35) — ở đây ta
# đang tìm "gần như cùng 1 ý", không phải "có liên quan tới câu hỏi".
DEDUP_SIMILARITY_THRESHOLD = 0.90

# Vùng "cùng chủ đề nhưng không hẳn cùng ý" — đủ thấp để không bị dedup bắt,
# đủ cao để đáng nghi ngờ là có thể mâu thuẫn (vd "thích cà phê" vs "thích trà"
# đều nói về "đồ uống ưa thích"). Dưới ngưỡng này coi như khác chủ đề, bỏ qua.
CONFLICT_CHECK_MIN_SIMILARITY = 0.55

CONFLICT_CHECK_SYSTEM_PROMPT = """
You are checking whether two statements about the same user are in DIRECT
CONTRADICTION (e.g. a preference, status, or fact that changed/reversed over
time) — versus simply being compatible, complementary, or about a different
specific detail.

Examples of conflict: "User thích cà phê" vs "User thích trà hơn cà phê";
"User đang độc thân" vs "User đã kết hôn".
Examples of NOT conflict: "User thích cà phê" vs "User thích đọc sách" (khác chủ đề);
"User thích cà phê" vs "User thích cà phê sữa" (chi tiết bổ sung, không mâu thuẫn).

Respond ONLY with a valid JSON object, no markdown, no explanation:
{"conflict": true} or {"conflict": false}
"""

def _check_conflict(old_content: str, new_content: str) -> bool:
    """Dùng LLM để phán đoán 2 fact có thực sự mâu thuẫn không (embedding không đủ
    tin cậy cho việc này vì phủ định thường không đổi nhiều vector). Lazy import
    để phần CRUD thuần túy vẫn test được độc lập."""
    try:
        import ollama
        from brain.model_config import get_chat_model_id

        response = ollama.chat(
            model=get_chat_model_id(),
            messages=[
                {"role": "system", "content": CONFLICT_CHECK_SYSTEM_PROMPT},
                {"role": "user", "content": f"Fact A (cũ): {old_content}\nFact B (mới): {new_content}"},
            ],
            format="json",
            options={"temperature": 0},
        )
        raw = response["message"]["content"].strip()
        parsed = json.loads(raw)
        return bool(parsed.get("conflict", False))
    except Exception as e:
        print(f"⚠️ Không kiểm tra được conflict, mặc định coi là KHÔNG mâu thuẫn (an toàn hơn): {e}")
        return False

def _supersede_semantic(target_id: int) -> None:
    """Đánh dấu 1 ký ức là đã lỗi thời (bị fact mới thay thế) — KHÁC với Hard Forget:
    vẫn giữ lại trong DB để tra cứu lịch sử, chỉ ẩn khỏi truy xuất bình thường và
    hạ confidence xuống thấp."""
    conn = _connect()
    try:
        conn.execute(
            "UPDATE semantic_memories SET status = 'superseded', confidence = confidence * 0.3 WHERE id = ?",
            (target_id,),
        )
        conn.commit()
    finally:
        conn.close()

def revive_semantic(target_id: int) -> bool:
    """Hoàn tác việc superseded (phòng khi LLM phán đoán conflict sai) — đưa lại về active."""
    conn = _connect()
    try:
        cur = conn.execute("UPDATE semantic_memories SET status = 'active' WHERE id = ?", (target_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()

def list_superseded_memories(limit: int = 100) -> List[Dict[str, Any]]:
    """Lịch sử các fact đã bị thay thế bởi fact mới hơn — dùng cho audit trong panel."""
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT id, content, confidence, scope, created_at, last_reinforced_at
            FROM semantic_memories WHERE status = 'superseded' ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()
    return [
        {"id": r[0], "content": r[1], "confidence": r[2], "scope": r[3], "created_at": r[4], "last_reinforced_at": r[5]}
        for r in rows
    ]

def _find_duplicate_semantic(embedding: List[float], min_similarity: float = DEDUP_SIMILARITY_THRESHOLD) -> Optional[Dict[str, Any]]:
    """Tìm ký ức active gần như trùng ý nhất với embedding cho trước (nếu có)."""
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT id, content, confidence, scope, derived_from, reinforcement_count, embedding
            FROM semantic_memories WHERE status = 'active' AND embedding IS NOT NULL
            """
        ).fetchall()
    finally:
        conn.close()

    best = None
    best_similarity = -1.0
    for r in rows:
        try:
            stored_embedding = json.loads(r[6])
        except (json.JSONDecodeError, TypeError):
            continue
        similarity = _cosine_similarity(embedding, stored_embedding)
        if similarity > best_similarity:
            best_similarity = similarity
            best = {
                "id": r[0], "content": r[1], "confidence": r[2], "scope": r[3],
                "derived_from": r[4], "reinforcement_count": r[5],
            }

    if best is not None and best_similarity >= min_similarity:
        best["similarity"] = best_similarity
        return best
    return None

def _reinforce_semantic(existing: Dict[str, Any], new_confidence: float, new_derived_from: Optional[List[int]]) -> int:
    """
    Củng cố 1 ký ức đã tồn tại thay vì tạo bản ghi mới trùng lặp:
    - Nâng confidence (lấy max của 2 giá trị + cộng thêm 1 chút vì có thêm bằng chứng, tối đa 1.0)
    - Cập nhật last_reinforced_at = bây giờ
    - Tăng reinforcement_count
    - Gộp danh sách episodic gốc (derived_from) để giữ đầy đủ nguồn gốc
    """
    now = time.time()
    merged_confidence = min(1.0, max(existing["confidence"], new_confidence) + 0.05)

    old_ids = {s for s in (existing["derived_from"] or "").split(",") if s}
    new_ids = {str(i) for i in (new_derived_from or [])}
    merged_ids = old_ids | new_ids
    merged_derived_from = ",".join(sorted(merged_ids)) if merged_ids else None

    conn = _connect()
    try:
        conn.execute(
            """
            UPDATE semantic_memories
            SET confidence = ?, last_reinforced_at = ?, reinforcement_count = reinforcement_count + 1, derived_from = ?
            WHERE id = ?
            """,
            (merged_confidence, now, merged_derived_from, existing["id"]),
        )
        conn.commit()
    finally:
        conn.close()
    return existing["id"]

def save_semantic_memory(
    content: str,
    confidence: float = 0.7,
    scope: str = "general",
    derived_from: Optional[List[int]] = None,
) -> Optional[int]:
    """Lưu 1 tri thức đã khái quát hóa. Trả về None nếu nội dung đã bị tombstone (Hard Forget)."""
    if is_tombstoned("semantic", content):
        print(f"⛔ Bỏ qua ghi semantic memory vì đã bị Hard Forget trước đó: {content[:50]}...")
        return None

    embedding = _embed_text(content)

    # Reinforcement/dedup: nếu đã có ký ức gần như cùng ý (similarity >= 0.90),
    # củng cố bản ghi cũ thay vì tạo bản ghi mới trùng lặp.
    if embedding is not None:
        duplicate = _find_duplicate_semantic(embedding)
        if duplicate is not None:
            reinforced_id = _reinforce_semantic(duplicate, confidence, derived_from)
            print(
                f"🔁 Reinforced ký ức #{reinforced_id} (similarity={duplicate['similarity']:.3f}) "
                f"thay vì tạo bản ghi mới trùng lặp."
            )
            return reinforced_id

        # Không trùng hẳn, nhưng có ứng viên cùng chủ đề (0.55–0.90) -> có thể
        # là fact đã thay đổi theo thời gian (vd "thích cà phê" -> "thích trà").
        # Nhờ LLM phán đoán thay vì chỉ dựa vào con số similarity (không đủ tin
        # cậy cho việc phát hiện phủ định/mâu thuẫn).
        conflict_candidate = _find_duplicate_semantic(embedding, min_similarity=CONFLICT_CHECK_MIN_SIMILARITY)
        if conflict_candidate is not None:
            if _check_conflict(conflict_candidate["content"], content):
                _supersede_semantic(conflict_candidate["id"])
                print(
                    f"⚠️ Phát hiện mâu thuẫn với ký ức #{conflict_candidate['id']} "
                    f"(\"{conflict_candidate['content'][:50]}...\") -> đánh dấu lỗi thời, lưu fact mới."
                )
            # Nếu không mâu thuẫn (chỉ là 2 fact khác nhau cùng chủ đề, vd
            # "thích cà phê" và "thích cà phê sữa"), không làm gì thêm — cứ để
            # code chạy tiếp xuống dưới để lưu fact mới như bình thường.

    embedding_json = json.dumps(embedding) if embedding is not None else None

    now = time.time()
    conn = _connect()
    try:
        cur = conn.execute(
            """
            INSERT INTO semantic_memories
                (content, content_hash, confidence, scope, derived_from, created_at, last_reinforced_at, status, embedding, reinforcement_count)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, 1)
            """,
            (
                content,
                _content_hash(content),
                confidence,
                scope,
                ",".join(str(i) for i in derived_from) if derived_from else None,
                now,
                now,
                embedding_json,
            ),
        )
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()

def search_semantic_memories(scope: Optional[str] = None, min_confidence: float = 0.0) -> List[Dict[str, Any]]:
    """Liệt kê THEO SQL THÔ (không xếp hạng theo độ liên quan) — dùng cho Management Panel,
    nơi cần xem TOÀN BỘ ký ức để quản lý, không phải trả lời 1 câu hỏi cụ thể."""
    conn = _connect()
    try:
        query = (
            "SELECT id, content, confidence, scope, status, created_at, reinforcement_count, last_reinforced_at "
            "FROM semantic_memories WHERE status = 'active' AND confidence >= ?"
        )
        params: List[Any] = [min_confidence]
        if scope:
            query += " AND scope = ?"
            params.append(scope)
        rows = conn.execute(query, params).fetchall()
    finally:
        conn.close()
    return [
        {
            "id": r[0], "content": r[1], "confidence": r[2],
            "effective_confidence": _decayed_confidence(r[2], r[7]),
            "scope": r[3], "status": r[4],
            "created_at": r[5], "reinforcement_count": r[6], "last_reinforced_at": r[7],
        }
        for r in rows
    ]

def search_semantic_memories_by_similarity(
    query: str,
    k: int = 5,
    min_confidence: float = 0.5,
    min_similarity: float = 0.35,
    scope: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Tìm ký ức LIÊN QUAN NGỮ NGHĨA tới `query`, dùng cosine similarity trên embedding
    đã lưu sẵn — đây là hàm nên dùng khi trả lời câu hỏi thật của người dùng
    (khác với search_semantic_memories ở trên, vốn chỉ để liệt kê cho panel).

    Ký ức chưa có embedding (lưu từ trước khi có tính năng này) sẽ bị bỏ qua ở
    đây — gọi backfill_missing_embeddings() để tính bù cho chúng.
    """
    query_embedding = _embed_text(query)
    if query_embedding is None:
        print("⚠️ Không tính được embedding cho câu hỏi -> bỏ qua similarity search semantic memory.")
        return []

    conn = _connect()
    try:
        sql = (
            "SELECT id, content, confidence, scope, status, created_at, embedding, last_reinforced_at "
            "FROM semantic_memories WHERE status = 'active' AND embedding IS NOT NULL"
        )
        params: List[Any] = []
        if scope:
            sql += " AND scope = ?"
            params.append(scope)
        rows = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    scored = []
    for r in rows:
        try:
            stored_embedding = json.loads(r[6])
        except (json.JSONDecodeError, TypeError):
            continue

        # Lọc theo confidence HIỆU LỰC (đã decay theo thời gian), không phải
        # confidence gốc trong DB — fact cũ lâu không được củng cố sẽ tự động
        # bị loại khỏi kết quả dù confidence gốc lúc tạo từng cao.
        effective_confidence = _decayed_confidence(r[2], r[7])
        if effective_confidence < min_confidence:
            continue

        similarity = _cosine_similarity(query_embedding, stored_embedding)
        if similarity >= min_similarity:
            scored.append(
                {
                    "id": r[0], "content": r[1], "confidence": effective_confidence,
                    "raw_confidence": r[2], "scope": r[3], "status": r[4],
                    "created_at": r[5], "similarity": similarity,
                }
            )

    scored.sort(key=lambda m: m["similarity"], reverse=True)
    return scored[:k]

def backfill_missing_embeddings() -> int:
    """Tính embedding bù cho các semantic memory cũ (lưu trước khi có similarity search).
    Trả về số lượng đã cập nhật."""
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, content FROM semantic_memories WHERE embedding IS NULL AND status = 'active'"
        ).fetchall()
    finally:
        conn.close()

    updated = 0
    for row_id, content in rows:
        embedding = _embed_text(content)
        if embedding is None:
            continue
        conn = _connect()
        try:
            conn.execute(
                "UPDATE semantic_memories SET embedding = ? WHERE id = ?",
                (json.dumps(embedding), row_id),
            )
            conn.commit()
            updated += 1
        finally:
            conn.close()
    return updated

# ==================== USER PROFILE ====================

def upsert_profile_fact(
    key: str,
    value: str,
    category: str = "khac",
    confidence: float = 0.7,
    scope: str = "general",
    source_ref: Optional[str] = None,
) -> None:
    """Ghi mới hoặc cập nhật 1 fact trong hồ sơ người dùng (sở thích/thông tin/mục tiêu/cam kết)."""
    if is_tombstoned("profile", f"{key}:{value}"):
        print(f"⛔ Bỏ qua cập nhật profile vì đã bị Hard Forget: {key}")
        return

    now = time.time()
    conn = _connect()
    try:
        existing = conn.execute(
            "SELECT id FROM user_profile WHERE key = ? AND status = 'active'", (key,)
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE user_profile
                SET value = ?, category = ?, confidence = ?, scope = ?, source_ref = ?, updated_at = ?
                WHERE id = ?
                """,
                (value, category, confidence, scope, source_ref, now, existing[0]),
            )
        else:
            conn.execute(
                """
                INSERT INTO user_profile (key, value, category, confidence, scope, source_ref, updated_at, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'active')
                """,
                (key, value, category, confidence, scope, source_ref, now),
            )
        conn.commit()
    finally:
        conn.close()

def get_profile() -> List[Dict[str, Any]]:
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT id, key, value, category, confidence, scope, updated_at
            FROM user_profile WHERE status = 'active'
            """
        ).fetchall()
    finally:
        conn.close()
    return [
        {"id": r[0], "key": r[1], "value": r[2], "category": r[3], "confidence": r[4], "scope": r[5], "updated_at": r[6]}
        for r in rows
    ]

# ==================== HARD FORGET (dùng cho Management Panel) ====================

def hard_forget(target_type: str, target_id: int, reason: str = "") -> bool:
    """
    target_type: "semantic" hoặc "profile".
    Đánh dấu record là tombstoned (ẩn khỏi truy xuất) + ghi tombstone để Dream
    không bao giờ tái tạo lại đúng nội dung này từ episodic cũ.
    """
    conn = _connect()
    try:
        if target_type == "semantic":
            row = conn.execute("SELECT content FROM semantic_memories WHERE id = ?", (target_id,)).fetchone()
            if not row:
                return False
            content = row[0]
            conn.execute("UPDATE semantic_memories SET status = 'tombstoned' WHERE id = ?", (target_id,))
        elif target_type == "profile":
            row = conn.execute("SELECT key, value FROM user_profile WHERE id = ?", (target_id,)).fetchone()
            if not row:
                return False
            content = f"{row[0]}:{row[1]}"
            conn.execute("UPDATE user_profile SET status = 'tombstoned' WHERE id = ?", (target_id,))
        else:
            raise ValueError(f"target_type không hợp lệ: {target_type}")

        conn.execute(
            "INSERT INTO tombstones (target_type, target_content_hash, reason, deleted_at) VALUES (?, ?, ?, ?)",
            (target_type, _content_hash(content), reason, time.time()),
        )
        conn.commit()
        return True
    finally:
        conn.close()

def update_confidence(target_type: str, target_id: int, new_confidence: float) -> bool:
    conn = _connect()
    try:
        table = "semantic_memories" if target_type == "semantic" else "user_profile"
        cur = conn.execute(f"UPDATE {table} SET confidence = ? WHERE id = ?", (new_confidence, target_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()

def update_scope(target_type: str, target_id: int, new_scope: str) -> bool:
    conn = _connect()
    try:
        table = "semantic_memories" if target_type == "semantic" else "user_profile"
        cur = conn.execute(f"UPDATE {table} SET scope = ? WHERE id = ?", (new_scope, target_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()

def edit_semantic_content(target_id: int, new_content: str) -> bool:
    embedding = _embed_text(new_content)
    embedding_json = json.dumps(embedding) if embedding is not None else None
    conn = _connect()
    try:
        cur = conn.execute(
            "UPDATE semantic_memories SET content = ?, content_hash = ?, embedding = ? WHERE id = ?",
            (new_content, _content_hash(new_content), embedding_json, target_id),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()

def list_tombstones(limit: int = 100) -> List[Dict[str, Any]]:
    """Nhật ký các lần Hard Forget — dùng cho audit trail trong Management Panel."""
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT id, target_type, target_content_hash, reason, deleted_at
            FROM tombstones ORDER BY id DESC LIMIT ?
            """,
            (limit,),
        ).fetchall()
    finally:
        conn.close()
    return [
        {"id": r[0], "target_type": r[1], "content_hash": r[2], "reason": r[3], "deleted_at": r[4]}
        for r in rows
    ]

def count_pending_episodic() -> int:
    conn = _connect()
    try:
        row = conn.execute("SELECT COUNT(*) FROM episodic_memories WHERE consolidated = 0").fetchone()
    finally:
        conn.close()
    return row[0] if row else 0

def count_total_episodic() -> int:
    conn = _connect()
    try:
        row = conn.execute("SELECT COUNT(*) FROM episodic_memories").fetchone()
    finally:
        conn.close()
    return row[0] if row else 0

# ==================== PERSON PHOTOS (Album gắn ảnh với tên người) ====================

def _clear_chat_history_reference(file_path: str) -> None:
    """Sau khi 1 file ảnh bị xóa khỏi đĩa, dọn luôn tham chiếu cũ trong
    chat_history.sqlite3 (nếu có) để tránh hiện cảnh báo "ảnh đã bị xóa"
    tồn đọng mãi trong lịch sử chat. Lazy import để giữ memory_store.py
    không phụ thuộc cứng vào chat_history.py (2 hệ thống lưu trữ độc lập)."""
    try:
        from brain.chat_history import clear_assistant_image_path
        clear_assistant_image_path(file_path)
    except Exception as e:
        print(f"⚠️ Không dọn được tham chiếu ảnh cũ trong chat_history: {e}")

# Số ảnh tối đa giữ lại cho MỖI người. Khi vượt, xóa ảnh CŨ NHẤT trước —
# xóa cả file trên đĩa lẫn dòng trong DB (không cần tombstone, vì đây là
# dọn dẹp tự động theo dung lượng, không phải Hard Forget do người dùng yêu cầu).
MAX_PHOTOS_PER_PERSON = 20

def _normalize_person_key(name: str) -> str:
    """Chuẩn hóa tên để so khớp không phân biệt hoa/thường, có/không dấu.
    Vd: "Nguyễn Văn A" và "nguyen van a" đều cho cùng 1 key."""
    text = name.strip().lower()
    nfkd = unicodedata.normalize("NFD", text)
    return "".join(c for c in nfkd if unicodedata.category(c) != "Mn")

def _trim_person_photos(person_key: str, cap: Optional[int] = None) -> int:
    """Giữ lại `cap` ảnh MỚI NHẤT của 1 người, xóa phần còn lại (cũ hơn) —
    cả file trên đĩa lẫn dòng trong DB. Trả về số ảnh đã xóa."""
    if cap is None:
        cap = MAX_PHOTOS_PER_PERSON

    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, file_path FROM person_photos WHERE person_key = ? AND status = 'active' ORDER BY ts DESC",
            (person_key,),
        ).fetchall()
    finally:
        conn.close()

    if len(rows) <= cap:
        return 0

    to_delete = rows[cap:]  # đã sort DESC theo ts -> phần dư ra là ảnh CŨ NHẤT
    ids_to_delete = [r[0] for r in to_delete]

    conn = _connect()
    try:
        qmarks = ",".join("?" for _ in ids_to_delete)
        conn.execute(f"DELETE FROM person_photos WHERE id IN ({qmarks})", ids_to_delete)
        conn.commit()
    finally:
        conn.close()

    for _, file_path in to_delete:
        try:
            Path(file_path).unlink(missing_ok=True)
        except Exception as e:
            print(f"⚠️ Không xóa được file ảnh cũ {file_path}: {e}")
        _clear_chat_history_reference(file_path)

    return len(ids_to_delete)

def save_person_photo(
    display_name: str,
    image_bytes: bytes,
    original_filename: str = "photo.jpg",
    caption: Optional[str] = None,
    source_ref: Optional[str] = None,
) -> str:
    """
    Lưu 1 ảnh vào album của 1 người: file ảnh lưu trên đĩa (không lưu base64
    trong DB), DB chỉ giữ đường dẫn. Mỗi người giữ NHIỀU ảnh theo thời gian
    (không ghi đè) — trả về đường dẫn file vừa lưu.
    """
    person_key = _normalize_person_key(display_name)
    person_dir = PERSON_PHOTOS_DIR / person_key
    person_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(original_filename).suffix or ".jpg"
    filename = f"{int(time.time() * 1000)}{ext}"
    file_path = person_dir / filename
    file_path.write_bytes(image_bytes)

    now = time.time()
    conn = _connect()
    try:
        conn.execute(
            """
            INSERT INTO person_photos
                (person_key, display_name, file_path, caption, source_ref, ts, status)
            VALUES (?, ?, ?, ?, ?, ?, 'active')
            """,
            (person_key, display_name, str(file_path), caption, source_ref, now),
        )
        conn.commit()
    finally:
        conn.close()

    _trim_person_photos(person_key)

    return str(file_path)

def get_person_photos(query_name: str, limit: int = 5) -> List[Dict[str, Any]]:
    """Lấy album ảnh của 1 người theo tên (mới nhất trước)."""
    person_key = _normalize_person_key(query_name)
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT id, person_key, display_name, file_path, caption, ts
            FROM person_photos
            WHERE person_key = ? AND status = 'active'
            ORDER BY ts DESC LIMIT ?
            """,
            (person_key, limit),
        ).fetchall()
    finally:
        conn.close()
    return [
        {"id": r[0], "person_key": r[1], "display_name": r[2], "file_path": r[3], "caption": r[4], "ts": r[5]}
        for r in rows
    ]

def list_known_people() -> List[str]:
    """Danh sách tên (display_name mới nhất) của tất cả người đã có ảnh trong album."""
    conn = _connect()
    try:
        rows = conn.execute(
            """
            SELECT DISTINCT person_key, display_name FROM person_photos
            WHERE status = 'active' ORDER BY ts DESC
            """
        ).fetchall()
    finally:
        conn.close()
    seen = set()
    names = []
    for person_key, display_name in rows:
        if person_key not in seen:
            seen.add(person_key)
            names.append(display_name)
    return names

def find_mentioned_person(user_input: str) -> Optional[str]:
    """
    Quét user_input xem có nhắc tới tên người nào ĐÃ có ảnh trong album không
    (so khớp nguyên từ, không phân biệt hoa/thường/dấu). Dùng khi user hỏi
    kiểu "ABC đẹp không" để tự động đính kèm ảnh của ABC vào câu trả lời.
    """
    normalized_input = _normalize_person_key(user_input)
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT DISTINCT person_key, display_name FROM person_photos WHERE status = 'active'"
        ).fetchall()
    finally:
        conn.close()

    for person_key, display_name in rows:
        if person_key and re.search(rf"\b{re.escape(person_key)}\b", normalized_input):
            return display_name
    return None

def delete_person_photo(photo_id: int) -> bool:
    """
    Xóa vĩnh viễn 1 ảnh cụ thể (file trên đĩa + dòng trong DB). Không cần
    tombstone: ảnh chỉ được thêm qua tag thủ công (không bị Dream tự tái
    tạo lại như semantic memory), nên không có rủi ro "hồi sinh" cần chặn.
    """
    conn = _connect()
    try:
        row = conn.execute("SELECT file_path FROM person_photos WHERE id = ?", (photo_id,)).fetchone()
        if not row:
            return False
        file_path = row[0]
        conn.execute("DELETE FROM person_photos WHERE id = ?", (photo_id,))
        conn.commit()
    finally:
        conn.close()

    try:
        Path(file_path).unlink(missing_ok=True)
    except Exception as e:
        print(f"⚠️ Không xóa được file ảnh {file_path}: {e}")
    _clear_chat_history_reference(file_path)

    return True

def hard_forget_person_photos(person_name: str, reason: str = "") -> int:
    """
    Hard Forget TOÀN BỘ album của 1 người — xóa vĩnh viễn cả file trên đĩa
    lẫn dòng trong DB (khác với episodic/semantic memory: ảnh là dữ liệu
    nhạy cảm hơn, giữ lại file sau khi user yêu cầu quên là không hợp lý,
    nên không dùng cơ chế soft-tombstone ở đây). Trả về số ảnh đã xóa.
    """
    person_key = _normalize_person_key(person_name)
    conn = _connect()
    try:
        rows = conn.execute(
            "SELECT id, file_path FROM person_photos WHERE person_key = ? AND status = 'active'",
            (person_key,),
        ).fetchall()
        if not rows:
            return 0
        conn.execute("DELETE FROM person_photos WHERE person_key = ?", (person_key,))
        conn.execute(
            "INSERT INTO tombstones (target_type, target_content_hash, reason, deleted_at) VALUES (?, ?, ?, ?)",
            ("person_photos", _content_hash(person_key), reason, time.time()),
        )
        conn.commit()
    finally:
        conn.close()

    for _, file_path in rows:
        try:
            Path(file_path).unlink(missing_ok=True)
        except Exception as e:
            print(f"⚠️ Không xóa được file ảnh {file_path}: {e}")
        _clear_chat_history_reference(file_path)

    return len(rows)


# ==================== IDLE / DREAM TRIGGER ====================

def touch_activity() -> None:
    """Gọi ở đầu MỖI request/thao tác của người dùng, để cập nhật mốc hoạt động gần nhất."""
    conn = _connect()
    try:
        conn.execute("DELETE FROM activity_log")
        conn.execute("INSERT INTO activity_log (last_activity_ts) VALUES (?)", (time.time(),))
        conn.commit()
    finally:
        conn.close()

def should_run_dream() -> bool:
    """
    True nếu khoảng cách giữa lần hoạt động trước và bây giờ vượt ngưỡng nhàn rỗi
    (nghĩa là user vừa AFK xong) -> nên chạy Dream TRƯỚC KHI xử lý câu hỏi mới.
    Gọi hàm này TRƯỚC touch_activity() của request hiện tại, để so sánh đúng
    với mốc hoạt động CUỐI CÙNG trước lúc quay lại.
    """
    conn = _connect()
    try:
        row = conn.execute(
            "SELECT last_activity_ts FROM activity_log ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        conn.close()
    if not row:
        return False  # chưa từng có hoạt động nào ghi nhận, chưa cần chạy Dream
    idle_seconds = time.time() - row[0]
    return idle_seconds >= IDLE_THRESHOLD_SECONDS