import datetime
import streamlit as st
from brain.memory_store import (
    get_profile,
    search_semantic_memories,
    list_tombstones,
    list_superseded_memories,
    revive_semantic,
    manually_reinforce_semantic,
    count_pending_episodic,
    count_total_episodic,
    MAX_EPISODIC_MEMORIES,
    upsert_profile_fact,
    save_semantic_memory,
    hard_forget,
    update_scope,
    update_confidence,
    edit_semantic_content,
    list_known_people,
    get_person_photos,
    delete_person_photo,
    hard_forget_person_photos,
    save_person_photo,
    MAX_PHOTOS_PER_PERSON,
)
from brain.dream import run_dream_consolidation

st.set_page_config(page_title="Quản lý Ký ức - ZERO", page_icon="🧠", layout="wide")

SCOPE_OPTIONS = ["general", "ca_nhan", "cong_viec", "tam_thoi"]
PROFILE_CATEGORY_OPTIONS = ["so_thich", "thong_tin_ca_nhan", "muc_tieu", "cam_ket", "khac"]

# ---- Bảo vệ trang: chỉ cho xem nếu đã đăng nhập ở trang chính ----
if not st.session_state.get("password_correct"):
    st.warning("🔒 Vui lòng đăng nhập ở trang chính (ZERO) trước khi vào Management Panel.")
    st.stop()

st.title("🧠 Quản lý Ký ức")
st.caption("Xem, sửa, đổi phạm vi hoặc xóa vĩnh viễn (Hard Forget) từng ký ức của Aley.")

def _fmt_ts(ts: float) -> str:
    try:
        return datetime.datetime.fromtimestamp(ts).strftime("%d/%m/%Y %H:%M")
    except Exception:
        return "—"

# ---------------- Thống kê tổng quan + Dream thủ công ----------------
profile_facts = get_profile()
semantic_memories = search_semantic_memories(min_confidence=0.0)
tombstones = list_tombstones()
pending_count = count_pending_episodic()
total_episodic = count_total_episodic()

col1, col2, col3, col4, col5 = st.columns(5)
col1.metric("Hồ sơ người dùng", len(profile_facts))
col2.metric("Tri thức dài hạn", len(semantic_memories))
col3.metric("Episodic chờ Dream", pending_count)
col3.caption(f"Tổng episodic: {total_episodic}/{MAX_EPISODIC_MEMORIES}")
if total_episodic >= MAX_EPISODIC_MEMORIES and pending_count > 0:
    st.warning(
        f"⚠️ Bảng episodic đang ở mức trần ({MAX_EPISODIC_MEMORIES} dòng). "
        f"Nếu Dream không chạy kịp, các lượt hội thoại cũ CHƯA được tổng hợp "
        f"có thể bị xóa mất trước khi kịp rút thành ký ức dài hạn. Hãy bấm "
        f"'Chạy Dream ngay' bên dưới hoặc kiểm tra xem Dream có đang lỗi không."
    )
col4.metric("Đã Hard Forget", len(tombstones))
with col5:
    st.write("")
    if st.button("🌙 Chạy Dream ngay", use_container_width=True):
        with st.spinner("Đang tổng hợp ký ức..."):
            result = run_dream_consolidation()
        if result.get("status") == "done":
            st.success(
                f"Xong! +{result['semantic_saved']} tri thức mới, "
                f"+{result['profile_updated']} cập nhật hồ sơ."
            )
        elif result.get("status") == "skipped":
            st.info("Chưa có episodic memory nào để tổng hợp.")
        else:
            st.error(f"Lỗi: {result.get('error')}")
        st.rerun()

st.divider()

tab_profile, tab_semantic, tab_photos, tab_add, tab_superseded, tab_tombstone = st.tabs(
    ["👤 Hồ sơ người dùng", "🧩 Tri thức dài hạn", "🖼️ Album ảnh", "➕ Thêm ký ức thủ công", "📜 Đã lỗi thời", "🪦 Nhật ký đã xóa"]
)

# ---------------- Tab 1: Hồ sơ người dùng ----------------
with tab_profile:
    if not profile_facts:
        st.info("Chưa có fact nào trong hồ sơ người dùng.")
    for fact in profile_facts:
        with st.expander(f"**{fact['key']}** — {fact['value']}  ·  cập nhật {_fmt_ts(fact['updated_at'])}"):
            c1, c2 = st.columns([3, 1])
            with c1:
                new_value = st.text_input("Giá trị", value=fact["value"], key=f"profile_value_{fact['id']}")
                new_category = st.selectbox(
                    "Danh mục", PROFILE_CATEGORY_OPTIONS,
                    index=PROFILE_CATEGORY_OPTIONS.index(fact["category"]) if fact["category"] in PROFILE_CATEGORY_OPTIONS else 4,
                    key=f"profile_cat_{fact['id']}",
                )
                new_scope = st.selectbox(
                    "Phạm vi", SCOPE_OPTIONS,
                    index=SCOPE_OPTIONS.index(fact["scope"]) if fact["scope"] in SCOPE_OPTIONS else 0,
                    key=f"profile_scope_{fact['id']}",
                )
                new_confidence = st.slider(
                    "Độ tin cậy", 0.0, 1.0, float(fact["confidence"]), 0.05,
                    key=f"profile_conf_{fact['id']}",
                )
            with c2:
                st.write("")
                st.write("")
                if st.button("💾 Lưu thay đổi", key=f"profile_save_{fact['id']}", use_container_width=True):
                    upsert_profile_fact(
                        key=fact["key"], value=new_value, category=new_category,
                        confidence=new_confidence, scope=new_scope,
                    )
                    st.success("Đã lưu.")
                    st.rerun()
                if st.button("🗑️ Xóa vĩnh viễn", key=f"profile_forget_{fact['id']}", use_container_width=True, type="primary"):
                    st.session_state[f"confirm_forget_profile_{fact['id']}"] = True

            if st.session_state.get(f"confirm_forget_profile_{fact['id']}"):
                st.error("Hành động này KHÔNG THỂ hoàn tác. Bạn chắc chắn muốn Hard Forget fact này?")
                cc1, cc2 = st.columns(2)
                if cc1.button("✅ Xác nhận xóa", key=f"confirm_yes_profile_{fact['id']}"):
                    hard_forget("profile", fact["id"], reason="Xóa thủ công từ Management Panel")
                    st.session_state.pop(f"confirm_forget_profile_{fact['id']}", None)
                    st.success("Đã xóa vĩnh viễn.")
                    st.rerun()
                if cc2.button("❌ Hủy", key=f"confirm_no_profile_{fact['id']}"):
                    st.session_state.pop(f"confirm_forget_profile_{fact['id']}", None)
                    st.rerun()

# ---------------- Tab 2: Tri thức dài hạn (Semantic) ----------------
with tab_semantic:
    if not semantic_memories:
        st.info("Chưa có tri thức dài hạn nào được tổng hợp.")
    for mem in semantic_memories:
        preview = mem["content"][:70] + ("..." if len(mem["content"]) > 70 else "")
        eff = mem.get("effective_confidence", mem["confidence"])
        decay_note = f" ⏳ hiệu lực còn {eff:.2f}" if eff < mem["confidence"] - 0.02 else ""
        with st.expander(
            f"{preview}  ·  gốc {mem['confidence']:.2f}{decay_note}  ·  "
            f"củng cố {mem.get('reinforcement_count', 1)} lần  ·  {_fmt_ts(mem['created_at'])}"
        ):
            c1, c2 = st.columns([3, 1])
            with c1:
                new_content = st.text_area("Nội dung", value=mem["content"], key=f"sem_content_{mem['id']}")
                new_scope = st.selectbox(
                    "Phạm vi", SCOPE_OPTIONS,
                    index=SCOPE_OPTIONS.index(mem["scope"]) if mem["scope"] in SCOPE_OPTIONS else 0,
                    key=f"sem_scope_{mem['id']}",
                )
                new_confidence = st.slider(
                    "Độ tin cậy", 0.0, 1.0, float(mem["confidence"]), 0.05,
                    key=f"sem_conf_{mem['id']}",
                )
            with c2:
                st.write("")
                st.write("")
                if st.button("💾 Lưu thay đổi", key=f"sem_save_{mem['id']}", use_container_width=True):
                    edit_semantic_content(mem["id"], new_content)
                    update_scope("semantic", mem["id"], new_scope)
                    update_confidence("semantic", mem["id"], new_confidence)
                    st.success("Đã lưu.")
                    st.rerun()
                if st.button("✅ Vẫn đúng (reset decay)", key=f"sem_reinforce_{mem['id']}", use_container_width=True):
                    manually_reinforce_semantic(mem["id"])
                    st.success("Đã xác nhận, độ tin cậy sẽ không còn giảm dần từ bây giờ.")
                    st.rerun()
                if st.button("🗑️ Xóa vĩnh viễn", key=f"sem_forget_{mem['id']}", use_container_width=True, type="primary"):
                    st.session_state[f"confirm_forget_sem_{mem['id']}"] = True

            if st.session_state.get(f"confirm_forget_sem_{mem['id']}"):
                st.error("Hành động này KHÔNG THỂ hoàn tác. Bạn chắc chắn muốn Hard Forget ký ức này?")
                cc1, cc2 = st.columns(2)
                if cc1.button("✅ Xác nhận xóa", key=f"confirm_yes_sem_{mem['id']}"):
                    hard_forget("semantic", mem["id"], reason="Xóa thủ công từ Management Panel")
                    st.session_state.pop(f"confirm_forget_sem_{mem['id']}", None)
                    st.success("Đã xóa vĩnh viễn.")
                    st.rerun()
                if cc2.button("❌ Hủy", key=f"confirm_no_sem_{mem['id']}"):
                    st.session_state.pop(f"confirm_forget_sem_{mem['id']}", None)
                    st.rerun()

# ---------------- Tab: Album ảnh ----------------

with tab_photos:
    known_people = list_known_people()
 
    with st.expander("➕ Thêm ảnh vào album", expanded=not known_people):
        target_mode = st.radio(
            "Người này là", ["Người đã có trong album", "Người mới"],
            horizontal=True, key="photo_add_mode",
        )
        if target_mode == "Người đã có trong album" and known_people:
            person_name = st.selectbox("Chọn người", known_people, key="photo_add_existing")
        else:
            person_name = st.text_input("Tên người (mới)", key="photo_add_new_name")
 
        uploaded_files = st.file_uploader(
            "Chọn ảnh (có thể chọn nhiều cùng lúc)",
            type=["jpg", "jpeg", "png"],
            accept_multiple_files=True,
            key="photo_add_uploader",
        )
        caption = st.text_input("Ghi chú (tùy chọn)", key="photo_add_caption")
 
        if st.button("💾 Lưu vào album", key="photo_add_submit"):
            if not person_name or not person_name.strip():
                st.warning("Cần nhập/chọn tên người.")
            elif not uploaded_files:
                st.warning("Cần chọn ít nhất 1 ảnh.")
            else:
                for f in uploaded_files:
                    save_person_photo(
                        display_name=person_name.strip(),
                        image_bytes=f.getvalue(),
                        original_filename=f.name,  # giữ đúng đuôi gốc (.png, .jpg...)
                        caption=caption.strip() or None,
                        source_ref="manual:panel",
                    )
                st.success(f"Đã thêm {len(uploaded_files)} ảnh vào album của {person_name.strip()}.")
                st.rerun()
 
    st.divider()
 
    if not known_people:
        st.info("Chưa có ai được lưu ảnh. Dùng form phía trên, hoặc gửi ảnh kèm câu 'đây là ảnh của <tên>' trong chat.")
    for person_name in known_people:
        photos = get_person_photos(person_name, limit=MAX_PHOTOS_PER_PERSON)
        with st.expander(f"👤 **{person_name}** — {len(photos)} ảnh"):
            if not photos:
                st.caption("Album trống (có thể vừa bị xóa).")
            else:
                cols = st.columns(4)
                for i, photo in enumerate(photos):
                    with cols[i % 4]:
                        try:
                            st.image(photo["file_path"], use_container_width=True)
                        except Exception:
                            st.caption("⚠️ Không đọc được file ảnh (có thể đã bị xóa/di chuyển)")
                        st.caption(_fmt_ts(photo["ts"]))
                        if st.button("🗑️ Xóa ảnh này", key=f"del_photo_{photo['id']}", use_container_width=True):
                            delete_person_photo(photo["id"])
                            st.success("Đã xóa ảnh.")
                            st.rerun()
 
            st.divider()
            if st.button(f"🗑️ Xóa TOÀN BỘ album của {person_name}", key=f"del_album_{person_name}", type="primary"):
                st.session_state[f"confirm_del_album_{person_name}"] = True
 
            if st.session_state.get(f"confirm_del_album_{person_name}"):
                st.error(f"Hành động này xóa VĨNH VIỄN toàn bộ ảnh của {person_name} (cả file trên đĩa). Chắc chắn?")
                cc1, cc2 = st.columns(2)
                if cc1.button("✅ Xác nhận xóa album", key=f"confirm_yes_album_{person_name}"):
                    count = hard_forget_person_photos(person_name, reason="Xóa thủ công từ Management Panel")
                    st.session_state.pop(f"confirm_del_album_{person_name}", None)
                    st.success(f"Đã xóa {count} ảnh của {person_name}.")
                    st.rerun()
                if cc2.button("❌ Hủy", key=f"confirm_no_album_{person_name}"):
                    st.session_state.pop(f"confirm_del_album_{person_name}", None)
                    st.rerun()

# ---------------- Tab 3: Thêm ký ức thủ công ----------------
with tab_add:
    add_type = st.radio("Loại ký ức", ["Hồ sơ người dùng", "Tri thức dài hạn"], horizontal=True)

    if add_type == "Hồ sơ người dùng":
        with st.form("add_profile_form", clear_on_submit=True):
            key = st.text_input("Key (vd: mon_an_yeu_thich)")
            value = st.text_input("Giá trị (vd: phở bò)")
            category = st.selectbox("Danh mục", PROFILE_CATEGORY_OPTIONS)
            scope = st.selectbox("Phạm vi", SCOPE_OPTIONS)
            confidence = st.slider("Độ tin cậy", 0.0, 1.0, 0.9, 0.05)
            submitted = st.form_submit_button("➕ Thêm vào hồ sơ")
            if submitted:
                if not key.strip() or not value.strip():
                    st.warning("Cần nhập đủ Key và Giá trị.")
                else:
                    upsert_profile_fact(
                        key=key.strip(), value=value.strip(), category=category,
                        confidence=confidence, scope=scope, source_ref="manual:panel",
                    )
                    st.success(f"Đã thêm fact '{key}' vào hồ sơ.")
                    st.rerun()
    else:
        with st.form("add_semantic_form", clear_on_submit=True):
            content = st.text_area("Nội dung tri thức")
            scope = st.selectbox("Phạm vi", SCOPE_OPTIONS)
            confidence = st.slider("Độ tin cậy", 0.0, 1.0, 0.9, 0.05)
            submitted = st.form_submit_button("➕ Thêm tri thức")
            if submitted:
                if not content.strip():
                    st.warning("Cần nhập nội dung.")
                else:
                    result = save_semantic_memory(content=content.strip(), confidence=confidence, scope=scope)
                    if result is None:
                        st.error("Nội dung này từng bị Hard Forget trước đó nên không thể thêm lại.")
                    else:
                        st.success("Đã thêm tri thức mới.")
                        st.rerun()

# ---------------- Tab 4: Đã lỗi thời (Superseded do conflict) ----------------
with tab_superseded:
    st.caption(
        "Các ký ức từng đúng nhưng đã bị 1 fact mới hơn thay thế (Aley phát hiện mâu "
        "thuẫn, ví dụ đổi sở thích). Vẫn được giữ lại để tra cứu lịch sử, không dùng "
        "để trả lời nữa — trừ khi bạn 'Khôi phục' lại."
    )
    superseded = list_superseded_memories()
    if not superseded:
        st.info("Chưa có ký ức nào bị đánh dấu lỗi thời.")
    for mem in superseded:
        c1, c2 = st.columns([4, 1])
        with c1:
            st.write(f"~~{mem['content']}~~")
            st.caption(f"độ tin cậy còn {mem['confidence']:.2f} · lỗi thời lúc {_fmt_ts(mem['last_reinforced_at'])}")
        with c2:
            if st.button("♻️ Khôi phục", key=f"revive_{mem['id']}", use_container_width=True):
                revive_semantic(mem["id"])
                st.success("Đã khôi phục về trạng thái active.")
                st.rerun()
        st.divider()

# ---------------- Tab 5: Nhật ký đã xóa (Tombstone) ----------------
with tab_tombstone:
    st.caption(
        "Danh sách các ký ức đã bị Hard Forget. Chỉ lưu hash nội dung (không lưu lại "
        "văn bản gốc) — dùng để chặn Dream tái tạo lại, không dùng để khôi phục."
    )
    if not tombstones:
        st.info("Chưa có ký ức nào bị Hard Forget.")
    else:
        for t in tombstones:
            st.write(
                f"🪦 `{t['target_type']}` · hash `{t['content_hash'][:12]}...` · "
                f"lý do: {t['reason'] or '—'} · lúc {_fmt_ts(t['deleted_at'])}"
            )