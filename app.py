import re
import uuid

import ollama
import streamlit as st

import history as store
from common import CHAT_MODEL, collection, embed

MAX_DISTANCE = 0.35  # cosine distance above this is treated as "not in the notes"

STYLE = """Write only bullet points: at most 4, each under 20 words, no repeated points.
**Bold** the key terms in every bullet. No headings, no paragraphs."""

NOTES_PROMPT = """You summarise excerpts from the user's study notes to answer a question.
Use only facts stated in the excerpts. If they don't answer it, write only: - Your notes don't cover this.
""" + STYLE

EXTRA_PROMPT = """You are a tutor. Add useful points that the notes answer is missing, from general knowledge.
If the notes answer contains a mistake, correct it.
""" + STYLE + """
Then write **Example:** and one short example. Use a code block only if the question is about programming."""

# A sample exchange: small models copy a format far better than they follow a description of it
NOTES_SAMPLE = [
    {"role": "user", "content": "Excerpts:\nA stack is a linear structure in which the element inserted last is the one "
                                "removed first. push and pop both take constant time.\n\nQuestion: What is a stack?"},
    {"role": "assistant", "content": "- A **stack** is a **linear** data structure\n"
                                     "- Order is **LIFO**: last in, first out\n- **push** and **pop** take **O(1)** time"}]
EXTRA_SAMPLE = [
    {"role": "user", "content": "Question: What is a stack?\n\nNotes answer:\n- Order is **LIFO**: last in, first out"},
    {"role": "assistant", "content": "- Used for **undo**, **recursion** and **bracket matching**\n"
                                     "- In Java, prefer **ArrayDeque** over the older **Stack** class\n\n**Example:**\n"
                                     "```java\nDeque<Integer> stack = new ArrayDeque<>();\nstack.push(1);\nstack.push(2);\n"
                                     "stack.pop(); // 2\n```"}]
REMINDER = "\n\n(Short bullets. Put ** around the key terms in every bullet, like **this**.)"
# shortcut: follow-ups are spotted by these words; let the model rewrite the query if real ones get missed
FOLLOW_UP = re.compile(r"\b(it|its|this|that|these|those|they|them|another|more|again|above|previous)\b", re.I)
NOT_COVERED = "- Your notes don't cover this."


@st.cache_resource
def db():
    return collection()


def search(query, k=6):
    r = db().query(query_embeddings=embed([query], "search_query"), n_results=k)
    return [(d, m) for d, m, dist in zip(r["documents"][0], r["metadatas"][0], r["distances"][0])
            if dist <= MAX_DISTANCE]


def ask(model, system, sample, history, prompt):
    messages = [{"role": "system", "content": system}, *sample, *history, {"role": "user", "content": prompt}]
    for part in ollama.chat(model=model, messages=messages, stream=True,
                            options={"num_ctx": 8192, "temperature": 0.2}):
        yield part["message"]["content"]


def new_lines(pieces, already):
    """Stream line by line, dropping bullets that were already shown."""
    seen, buffer = {line.strip() for line in already.splitlines()}, ""
    for piece in pieces:
        buffer += piece
        *lines, buffer = buffer.split("\n")
        for line in lines:
            if not (line.startswith("- ") and line.strip() in seen):
                yield line + "\n"
    if buffer.strip() not in seen:
        yield buffer


def reply(model, question, query, sources, history):
    yield "### From your notes\n"
    notes = NOT_COVERED
    if sources:
        excerpts = "\n\n---\n\n".join(d for d, _ in sources)
        notes = ""
        for piece in ask(model, NOTES_PROMPT, NOTES_SAMPLE, [], f"Excerpts:\n{excerpts}\n\nQuestion: {query}{REMINDER}"):
            notes += piece
            yield piece
    else:
        yield notes
    yield "\n\n### Extra (general knowledge)\n"
    task = "Do not repeat the notes answer: write only NEW points (uses, pitfalls, tips), then the example."
    prompt = f"Question: {question}\n\nNotes answer:\n{notes}\n\n{task}" if sources else f"Question: {question}"
    yield from new_lines(ask(model, EXTRA_PROMPT, EXTRA_SAMPLE, history, prompt + REMINDER), notes)


def show_sources(sources):
    if sources:
        with st.expander(f"Sources ({len(sources)})"):
            for doc, meta in sources:
                st.markdown(f"**{meta['file']}** {meta['page']}")
                st.text(doc.split("\n", 1)[1])


st.title("Chat with my notes")
if not db().count():
    st.warning("The database is empty. Index a folder first (see the README).")
    st.stop()

models = [m.model for m in ollama.list().models if "embed" not in m.model]
if not models:
    st.warning(f"No chat model installed. Run: ollama pull {CHAT_MODEL}")
    st.stop()

chat = st.session_state.setdefault("chat", uuid.uuid4().hex)
with st.sidebar:
    model = st.selectbox("Model", models, index=models.index(CHAT_MODEL) if CHAT_MODEL in models else 0)
    if st.button("New chat", type="primary", width="stretch"):
        st.session_state.chat = uuid.uuid4().hex
        st.rerun()
    for saved, title in store.chats():
        if st.button(title[:40], key=saved, disabled=saved == chat, width="stretch"):
            st.session_state.chat = saved
            st.rerun()

history = store.load(chat)
for msg in history:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        show_sources(msg.get("sources"))

if question := st.chat_input("Ask about your notes"):
    st.chat_message("user").markdown(question)
    recent, query = [], question
    if history and len(question.split()) <= 8 and FOLLOW_UP.search(question):
        query = f"{history[-2]['content']} {question}"
        # headings are dropped so the model does not copy them into its section
        recent = [{"role": m["role"], "content": re.sub(r"(?m)^###.*\n?", "", m["content"])[:1500]} for m in history[-2:]]
    sources = search(query)
    with st.chat_message("assistant"):
        answer = st.write_stream(reply(model, question, query, sources, recent))
        show_sources(sources)
    store.save(chat, [{"role": "user", "content": question},
                      {"role": "assistant", "content": answer, "sources": sources}])
    st.rerun()  # show the new chat in the sidebar
