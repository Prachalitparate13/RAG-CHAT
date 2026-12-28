"""Admin page: upload files, which are indexed and then kept in <notes folder>/uploads."""
import hmac
from pathlib import Path

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

import history
from common import collection
from ingest import SAVED_DIR, file_hash, files, index_file


def add(col, root, filename, data):
    """Index one upload, then save it. Returns its number of chunks; 0 means nothing readable, so nothing saved."""
    name = f"uploads/{Path(filename).name}"
    members = list(files(name, data))
    count = sum(index_file(col, n, d) for n, d in members)
    if not count:
        return 0
    # saved last: a broken file left in the folder would make every later ingest.py run skip its clean-up
    target = root / name
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(data)
    # shortcut: files removed from a re-uploaded zip stay searchable until ingest.py next runs
    for n, d in members:
        col.delete(where={"$and": [{"file": n}, {"hash": {"$ne": file_hash(d)}}]})
    history.forget()
    return count


st.title("Admin: add files")
try:
    password = st.secrets.get("admin_password")
except StreamlitSecretNotFoundError:
    password = None
if not password:
    st.warning('Uploads are off. Add admin_password = "..." to .streamlit/secrets.toml, then restart.')
    st.stop()
if not st.session_state.get("admin"):
    typed = st.text_input("Admin password", type="password")
    if typed and hmac.compare_digest(typed.encode(), str(password).encode()):
        st.session_state.admin = True
        st.rerun()
    if typed:
        st.error("Wrong password.")
    st.stop()

root = Path(SAVED_DIR.read_text(encoding="utf-8")) if SAVED_DIR.exists() else None
if not root or not root.is_dir():
    st.warning("No notes folder yet. Index a folder first (see the README).")
    st.stop()

st.caption(f"Files are kept in {root / 'uploads'}. Uploading the same name again replaces the earlier upload.")
with st.form("upload", clear_on_submit=True):
    uploads = st.file_uploader("Files", accept_multiple_files=True)
    submitted = st.form_submit_button("Add to database", type="primary")
if submitted:
    for upload in uploads:
        try:
            with st.spinner(f"Indexing {upload.name}"):
                count = add(collection(), root, upload.name, upload.getvalue())
        except Exception as e:
            st.error(f"{upload.name}: {e}")
            continue
        if count:
            st.success(f"{upload.name}: {count} chunks searchable")
        else:
            st.warning(f"{upload.name}: no readable text, not added")
