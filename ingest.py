"""Index a folder into the vector DB: python ingest.py <folder>. The folder is remembered for next time.

Safe to re-run: only new or changed files are embedded. Files no longer in the folder are dropped from the DB."""
import email
import hashlib
import io
import sys
import zipfile
from pathlib import Path, PurePosixPath

import docx
import openpyxl
import pptx
import pymupdf
from bs4 import BeautifulSoup

import history
from common import collection, embed

TEXT = {".txt", ".md", ".java", ".py", ".js", ".ts", ".sql", ".xml", ".wsdl", ".xsd", ".json",
        ".properties", ".yml", ".yaml", ".c", ".cpp", ".sh", ".gradle"}
SKIP_DIRS = {".git", ".idea", "node_modules", "target", "out", "__MACOSX"}
HERE = Path(__file__).parent
SAVED_DIR = HERE / "notes_path.txt"
SKIP_LIST = HERE / "skip.txt"  # optional: file names to leave out, one per line
SKIP_FILES = set(SKIP_LIST.read_text(encoding="utf-8").split("\n")) if SKIP_LIST.exists() else set()
MAX_BYTES = 200_000_000  # also stops a zip bomb from filling memory


pymupdf.TOOLS.mupdf_display_errors(False)  # noisy warnings; real failures still raise


def html_text(data):
    soup = BeautifulSoup(data, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg"]):
        tag.decompose()
    return soup.get_text("\n", strip=True)


def pages(name, data):
    """Return [(page_label, text)] for one file; [] for types we do not read."""
    ext = PurePosixPath(name).suffix.lower()
    if ext in {".pdf", ".epub"}:
        with pymupdf.open(stream=data, filetype=ext[1:]) as doc:
            return [(f"page {i + 1}", p.get_text()) for i, p in enumerate(doc)]
    if ext in TEXT:
        return [("", data.decode("utf-8", errors="replace"))]
    if ext in {".html", ".htm"}:
        return [("", html_text(data))]
    if ext in {".mhtml", ".mht"}:
        parts = email.message_from_bytes(data).walk()
        return [("", html_text(p.get_payload(decode=True))) for p in parts if p.get_content_type() == "text/html"]
    if ext == ".docx":
        d = docx.Document(io.BytesIO(data))
        rows = [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows]
        return [("", "\n".join([p.text for p in d.paragraphs] + rows))]
    if ext == ".pptx":
        slides = pptx.Presentation(io.BytesIO(data)).slides
        return [(f"slide {i + 1}", "\n".join(s.text_frame.text for s in slide.shapes if s.has_text_frame))
                for i, slide in enumerate(slides)]
    if ext == ".xlsx":
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        return [(s.title, "\n".join(" | ".join(str(v) for v in row if v is not None)
                                    for row in s.iter_rows(values_only=True))) for s in book]
    return []


def files(name, data, depth=0):
    """Yield (name, bytes), looking inside zips."""
    if PurePosixPath(name).suffix.lower() != ".zip":
        yield name, data
        return
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for info in z.infolist():
            path = PurePosixPath(info.filename)
            if info.is_dir() or SKIP_DIRS & set(path.parts) or path.name.startswith("._") or path.name in SKIP_FILES:
                continue
            if info.file_size > MAX_BYTES or depth >= 2:
                print(f"SKIPPED (too big or too deeply zipped): {name}/{info.filename}")
                continue
            try:
                yield from files(f"{name}/{info.filename}", z.read(info), depth + 1)
            except Exception as e:  # encrypted or corrupt member
                print(f"FAILED {name}/{info.filename}: {e}")


def file_hash(data):
    return hashlib.sha256(data).hexdigest()[:24]


def chunks(text, size=1200, overlap=200):
    text = text.strip()
    out, start = [], 0
    while start < len(text):
        end = start + size
        if end < len(text):
            cut = text.rfind("\n", start + size // 2, end)
            end = cut if cut > 0 else end
        out.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - overlap
    return [c for c in out if len(c) > 30]


def walk(root):
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        # "*_files" folders are the assets of saved web pages
        if not path.is_file() or path.name.startswith("~$") or path.name in SKIP_FILES or any(p in SKIP_DIRS or p.endswith("_files") for p in parts):
            continue
        if path.stat().st_size > MAX_BYTES:
            print(f"SKIPPED (too big): {path}")
            continue
        yield "/".join(parts), path


def index_file(col, name, data):
    """Chunk, embed and store one file. Returns its number of chunks; 0 means no readable text."""
    digest = file_hash(data)
    found = [(label, c) for label, text in pages(name, data) for c in chunks(text)]
    # the last chunk is written last, so its presence means the file is complete
    if not found or col.get(ids=[f"{digest}-{len(found) - 1}"])["ids"]:
        return len(found)
    for i in range(0, len(found), 32):
        batch = found[i:i + 32]
        docs = [f"{name}\n{c}" for _, c in batch]
        col.upsert(ids=[f"{digest}-{i + j}" for j in range(len(batch))],
                   documents=docs,
                   embeddings=embed(docs, "search_document"),
                   metadatas=[{"file": name, "page": label, "hash": digest} for label, _ in batch])
    return len(found)


def main():
    folder = sys.argv[1] if len(sys.argv) > 1 else SAVED_DIR.read_text(encoding="utf-8") if SAVED_DIR.exists() else ""
    if not folder or not Path(folder).is_dir():
        sys.exit(f"Folder not found: {folder!r}. Usage: python ingest.py <folder>")
    root = Path(folder).resolve()
    seen, failed, empty = set(), [], []
    todo = list(walk(root))
    if not todo:
        sys.exit(f"No files in {root}. The database was left unchanged.")
    SAVED_DIR.write_text(str(root), encoding="utf-8")
    col = collection()
    for n, (rel, path) in enumerate(todo, 1):
        print(f"[{n}/{len(todo)}] {rel}", flush=True)
        try:
            members = list(files(rel, path.read_bytes()))
        except Exception as e:
            failed.append(f"{rel}: {e}")
            continue
        for name, data in members:
            digest = file_hash(data)
            if digest in seen:
                continue  # duplicate copy
            seen.add(digest)
            try:
                count = index_file(col, name, data)
            except Exception as e:
                failed.append(f"{name}: {e}")
                seen.discard(digest)
                continue
            if not count and PurePosixPath(name).suffix.lower() in {".pdf", ".pptx", ".docx"}:
                empty.append(name)

    # drop chunks of files that were deleted or changed; skipped on failures so nothing good is lost
    if not failed:
        stale = [i for i, m in zip(*(col.get(include=["metadatas"])[k] for k in ("ids", "metadatas")))
                 if m["hash"] not in seen]
        for i in range(0, len(stale), 5000):
            col.delete(ids=stale[i:i + 5000])
    history.forget()
    print(f"\nDone. {col.count()} chunks in the database.")
    print(f"No readable text ({len(empty)}):", *empty, sep="\n  ")
    print(f"Failed ({len(failed)}):", *failed, sep="\n  ")


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    main()
