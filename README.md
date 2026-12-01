# 🌐 Polyglot AI

A Flask-based multilingual AI chat app powered by Google Gemini. You can chat in multiple languages, stream Markdown responses, attach PDF or text files for follow-up Q&A, dictate with your mic, and keep separate conversation threads saved per user in SQLite.

## What it does

- **Multilingual chat with streaming**: Replies stream in real time using `google-genai` and render safely as Markdown (lists, tables, headings, and syntax-highlighted code blocks with a copy button).
- **Conversation threads**: Start new chats, switch between threads, rename or delete them, and delete individual messages. Older threads automatically build a rolling summary so context isn't lost after 20 messages.
- **PDF and TXT Q&A**: Upload `.pdf` or `.txt` files (up to 10 MB) right from the chat bar to get a summary and ask follow-up questions about the file contents.
- **Live context**: When you ask about the current time, weather, news, or live prices, it pulls the server clock, `wttr.in` weather, Google News RSS headlines, or DuckDuckGo search snippets into the prompt.
- **Voice input & TTS**: Uses browser speech recognition where supported and falls back to `MediaRecorder` + Gemini audio transcription (`/transcribe`), with optional read-aloud replies and a stop button.
- **Auth & admin console**: Session-based login/registration with `pbkdf2:sha256` password hashing, CSRF protection, rate limiting (`Flask-Limiter`), password updates, and an `/admin` view for managing user roles and accounts.

---
## 🗂️ Project Structure

```text
Polyglot-AI/
├── app.py                  # Flask app factory, security middleware, and WSGI/dev entrypoint
├── config.py               # Environment config, model fallback list, language & upload settings
├── extensions.py           # SQLAlchemy, LoginManager, and Flask-Limiter instances
├── models.py               # User, Conversation, ChatMessage, ConversationDocument & safe migrations
├── requirements.txt        # Python dependencies
├── routes/
│   ├── auth.py             # /register, /login, /logout, /account/password
│   ├── chat.py             # /, /conversations, /chat (JSON & SSE), /upload, /transcribe, /history, /prefs
│   └── admin.py            # /admin dashboard and user management routes
├── services/
│   ├── llm.py              # google-genai client, streaming, model fallback & audio transcription
│   ├── chat_service.py     # Prompt builder, rolling summary memory & context assembly
│   ├── documents.py        # PDF/TXT extraction, text chunking & chunked summarization
│   └── realtime.py         # Server clock, weather, news RSS & web snippet lookup
├── static/
│   ├── auth.css            # Login & registration styling
│   ├── style.css           # Main workspace Light/Dark & responsive styling
│   └── script.js           # Streaming client, Markdown renderer, threads, voice & upload handlers
├── templates/
│   ├── index.html          # Main chat workspace
│   ├── login.html          # Sign-in page
│   ├── register.html       # Registration page
│   └── admin.html          # Admin console
├── tests/                  # Isolated pytest unit & integration test suite
└── uploads/                # Temporary upload staging folder (.gitkeep tracked)
```

---

## Project layout

- `app.py` — Flask app factory, security middleware, and dev/Waitress runner
- `config.py`, `extensions.py`, `models.py` — Configuration, extensions, SQLite models, and safe schema migrations
- `routes/` — `auth.py`, `chat.py`, `admin.py`
- `services/` — `llm.py` (`google-genai`), `chat_service.py`, `documents.py`, `realtime.py`
- `templates/` & `static/` — HTML templates, light/dark styles, and client JS
- `tests/` — `pytest` suite using isolated temporary SQLite databases

## Setup

1. Clone the repo and move into the folder:

   ```bash
   git clone https://github.com/Shikha252/Polyglot-AI.git
   cd Polyglot-AI
   ```

2. Create a virtual environment and install dependencies:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

   On macOS/Linux:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and add your Gemini API key and a secret key:

   ```env
   GEMINI_API_KEY=your_google_gemini_api_key_here
   SECRET_KEY=replace_with_a_long_random_secret_key
   ```

4. Start the server:

   ```bash
   python app.py
   ```

   Or run it with Waitress:

   ```bash
   waitress-serve --listen=127.0.0.1:5000 app:app
   ```

Then open `http://127.0.0.1:5000`. The first account you register becomes an admin (you can also set `ADMIN_USERS` in `.env`).

## Running tests

All tests run against temporary SQLite databases with external API calls mocked:

```bash
pytest -v
```

## Notes

- `.env`, `.secret_key`, `app.db`, and uploaded files are ignored in `.gitignore`.
- Temporary uploaded files are deleted right after text extraction; extracted chunks stay in SQLite for Q&A inside that thread.

## 🛠️ Tech Stack

- **Backend**: Python, Flask, Flask-Login, Flask-SQLAlchemy, Flask-Limiter, Waitress
- **AI & Parsing**: Google GenAI SDK (`google-genai`), PyPDF2, BeautifulSoup4, `langdetect`, `requests`
- **Frontend**: HTML5, CSS3, Vanilla JavaScript, Bootstrap 5 (Auth & Admin), Web Speech API & MediaRecorder


## Author

Shikha Patel - B.tech (CS)
