import re
import uuid

import ollama
import streamlit as st

import history as store
from common import CHAT_MODEL, collection, embed

# Cosine distance above this is "not in the notes". Covered and uncovered questions overlap around 0.27-0.36,
# so this only stops the clear cases; NOTES_PROMPT makes the model refuse the rest.
MAX_DISTANCE = 0.38
SAME_QUESTION = 0.08  # only a shortlist: opposite questions can be 0.01 apart, so the model confirms the match

NOT_COVERED = "- Your notes don't cover this."
NOTES_PROMPT = """You answer a question using excerpts from the user's study notes. Use only facts stated in the excerpts.
If they don't answer it, write only: - Your notes don't cover this.
Otherwise write exactly these two sections and nothing else:
### Definition
One or two short sentences saying what it is.
### Problem it solves
At most 3 bullets, each under 20 words: what goes wrong or is hard without it, and how it helps.
**Bold** the key terms. No code."""

CODE_PROMPT = """You are a Java tutor. Write one short, complete Java example that answers the question.
Reply with a single ```java code block and nothing else: under 30 lines, with the imports it needs, a main method where
possible, and short comments on the key lines."""

# A sample exchange: small models copy a format far better than they follow a description of it
NOTES_SAMPLE = [
    {"role": "user", "content": "Excerpts:\nA stack is a linear structure in which the element inserted last is the one "
                                "removed first. push and pop both take constant time. It is used to undo actions, because "
                                "the latest action must be reversed first.\n\nQuestion: What is a stack?"},
    {"role": "assistant", "content": "### Definition\nA **stack** is a **linear** data structure where the last element "
                                     "inserted is the first removed (**LIFO**).\n\n### Problem it solves\n"
                                     "- Some tasks, like **undo**, must reverse the **latest action** first\n"
                                     "- It gives that element in **constant time** with **push** and **pop**"},
    # without a refusal to copy, the model answers from any excerpt, even for "hello"
    {"role": "user", "content": "Excerpts:\nclass Greeter { void greet() { System.out.println(\"Good morning\"); } }"
                                "\n\nQuestion: good morning"},
    {"role": "assistant", "content": NOT_COVERED}]
CODE_SAMPLE = [
    {"role": "user", "content": "Question: What is a stack?\n\nAnswer:\nA **stack** is a **LIFO** data structure."},
    {"role": "assistant", "content": "```java\nimport java.util.ArrayDeque;\nimport java.util.Deque;\n\n"
                                     "public class StackExample {\n    public static void main(String[] args) {\n"
                                     "        Deque<Integer> stack = new ArrayDeque<>();\n        stack.push(1);\n"
                                     "        stack.push(2);\n        System.out.println(stack.pop()); // 2: last in, first out\n"
                                     "    }\n}\n```"}]
REMINDER = "\n\n(Use the headings ### Definition and ### Problem it solves. Put ** around the key terms, like **this**.)"
# shortcut: follow-ups are spotted by these words; let the model rewrite the query if real ones get missed
FOLLOW_UP = re.compile(r"\b(it|its|this|that|these|those|they|them|another|more|again|above|previous)\b", re.I)
REFUSED = re.compile(r"notes don.t cover", re.I)
CODE_HEADING = "### Java code\n*Written by the model, not taken from your notes*"

SAME_PROMPT = """Two questions are given. Reply yes if one answer would be correct for both, or no if any detail differs \
(a different thing, number, direction, or a 'not'). Reply with one word."""
SAME_SAMPLE = [{"role": role, "content": text} for a, b, verdict in [
    ("What is a stack?", "Explain stacks", "yes"),
    ("advantages of threads", "disadvantages of threads", "no"),
    ("copy a file to a folder", "copy a folder to a file", "no"),
    ("tcp vs udp", "What is the difference between TCP and UDP?", "yes"),
] for role, text in [("user", f"1. {a}\n2. {b}\nSame?"), ("assistant", verdict)]]


@st.cache_resource
def db():
    return collection()


def search(vector, k=6):
    r = db().query(query_embeddings=[vector], n_results=k)
    return [(d, m) for d, m, dist in zip(r["documents"][0], r["metadatas"][0], r["distances"][0])
            if dist <= MAX_DISTANCE]


def ask(model, system, sample, history, prompt, temperature=0.2):
    messages = [{"role": "system", "content": system}, *sample, *history, {"role": "user", "content": prompt}]
    for part in ollama.chat(model=model, messages=messages, stream=True,
                            options={"num_ctx": 8192, "temperature": temperature}):
        yield part["message"]["content"]


def reusable(model, question, vector):
    """Return (question, answer, sources) of an earlier question that means the same, or None."""
    found = store.closest(model, vector)
    if not found or found[0] > SAME_QUESTION:
        return None
    earlier = found[1]
    if earlier.lower() != question.lower():
        verdict = "".join(ask(model, SAME_PROMPT, SAME_SAMPLE, [], f"1. {earlier}\n2. {question}\nSame?", temperature=0))
        if not verdict.strip().lower().startswith("yes"):
            return None
    return found[1:]


def reply(model, question, query, sources, history):
    if not sources:
        yield NOT_COVERED
        return
    excerpts, notes = "\n\n---\n\n".join(d for d, _ in sources), ""
    for piece in ask(model, NOTES_PROMPT, NOTES_SAMPLE, [], f"Excerpts:\n{excerpts}\n\nQuestion: {query}{REMINDER}"):
        notes += piece
        yield piece
    if REFUSED.search(notes):
        return
    yield f"\n\n{CODE_HEADING}\n\n"
    yield from ask(model, CODE_PROMPT, CODE_SAMPLE, history, f"Question: {question}\n\nAnswer:\n{notes}")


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
    vector = embed([query], "search_query")[0]
    # a follow-up depends on the chat before it, so its answer is never reused
    reused = None if recent else reusable(model, question, vector)
    with st.chat_message("assistant"):
        if reused:
            earlier, answer, sources = reused
            answer = f"*Reused from: {earlier}*\n\n{answer}"
            st.markdown(answer)
        else:
            sources = search(vector)
            answer = st.write_stream(reply(model, question, query, sources, recent))
            if CODE_HEADING not in answer:
                sources = []  # refused: the closest files did not answer it
            elif not recent:
                store.remember(model, question, vector, answer, sources)
        show_sources(sources)
    store.save(chat, [{"role": "user", "content": question},
                      {"role": "assistant", "content": answer, "sources": sources}])
    st.rerun()  # show the new chat in the sidebar
