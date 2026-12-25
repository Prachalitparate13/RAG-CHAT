import io
import zipfile

from ingest import chunks, files, pages

text = "\n".join(f"line {i} " + "x" * 50 for i in range(200))
parts = chunks(text)
assert all(len(p) <= 1200 for p in parts)
assert all(any(f"line {i} " in p for p in parts) for i in range(200)), "text lost while chunking"
assert chunks("") == []

buf = io.BytesIO()
with zipfile.ZipFile(buf, "w") as z:
    z.writestr("src/A.java", "class A {}")
    z.writestr("__MACOSX/src/._A.java", "junk")
assert [n for n, _ in files("a.zip", buf.getvalue())] == ["a.zip/src/A.java"]
assert pages("p.html", b"<p>hi</p><script>bad()</script>") == [("", "hi")]
assert pages("x.png", b"123") == []
print("ok")
