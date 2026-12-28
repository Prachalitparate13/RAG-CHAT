# RAG Chat

A fun project: chat with your own files, fully on your own computer. No API key and no cloud.

Point it at a folder and ask questions. Each answer has the same layout:

- **Definition** and **Problem it solves**: taken from your files, with the sources listed
- **Java code**: a short example written by the model, not taken from your files

If your files don't cover a question, it says so and stops, with no answer from general knowledge.

It reads PDF, EPUB, Word, PowerPoint, Excel, HTML, text, Markdown and code files, including inside zips. Scanned PDFs and images are not read (no OCR).

## Architecture

```mermaid
flowchart LR
    subgraph Indexing
        A[Your folder] --> B[ingest.py<br/>read text, skip duplicates]
        B --> C[Split into chunks]
        C --> D[nomic-embed-text<br/>text to vectors]
        U[Admin page<br/>upload files] --> C
        U -->|keeps a copy in uploads/| A
    end
    D --> E[(ChromaDB)]
    subgraph Chatting
        F[Browser] -->|question| G[app.py<br/>Streamlit]
        G <-->|same question before?| K[(SQLite<br/>saved answers)]
        G --> H[nomic-embed-text<br/>question to vector]
        G --> I[Chat model<br/>via Ollama]
        I -->|answer + sources| F
        G <--> J[(SQLite<br/>chat history)]
    end
    H --> E
    E -->|closest chunks| G
```

## Setup

You need [Git](https://git-scm.com), [Python 3.12](https://www.python.org/downloads/) and [Ollama](https://ollama.com/download) (open and running).

**1. Get the code**

```
git clone https://github.com/Prachalitparate13/RAG-CHAT.git
cd RAG-CHAT
```

**2. Install the libraries**

Windows:

```
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

macOS / Linux:

```
python3.12 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

**3. Download the models**

```
ollama pull nomic-embed-text
ollama pull qwen2.5:3b
```

`nomic-embed-text` is required for search. For answers, pull one or more [Ollama models](https://ollama.com/library):

| Model | Good for |
|---|---|
| `qwen2.5:3b` | Default. Fast, fits a 4 GB graphics card |
| `llama3.1:8b` | Larger, much slower if it does not fit on your graphics card |

**4. Index your folder**

Windows: `index.bat "C:\path\to\your\folder"`

macOS / Linux: `.venv/bin/python ingest.py "/path/to/your/folder"`

The folder is remembered, so run it again without a path after your files change. It indexes one folder at a time: a new folder replaces the old one.

**5. Start the chat**

Windows: `start.bat`

macOS / Linux: `.venv/bin/streamlit run app.py`

It opens at http://localhost:8501. Pick the model in the sidebar; every chat model you have pulled is listed. To change the default, edit `CHAT_MODEL` in `common.py`.

## Add files from the browser

1. Create `.streamlit/secrets.toml` with one line: `admin_password = "choose-one"`
2. Restart the chat and open **Admin** in the sidebar
3. Enter the password, pick files, and click **Add to database**

The files are searchable straight away. They are kept in an `uploads` folder inside your indexed folder, so later runs of `ingest.py` keep them. Uploading the same name again replaces the earlier upload. To remove one, delete it from `uploads` and run `index.bat`.

## Reused answers

Asking the same thing again, even in slightly different words, reuses the earlier answer and shows which question it came from. Similar questions are found by their vectors, then the chat model confirms they mean the same. Follow-up questions always get a new answer.

Saved answers are cleared whenever you upload files or run `ingest.py`. If a saved answer is bad, run `index.bat` to clear them.

## Your data

Everything stays on your computer. The index (`db/`), chats (`history.db`) and your folder path are ignored by git. To erase them, delete `db/` and `history.db`.

Small models make mistakes, so check anything important against the listed sources.
