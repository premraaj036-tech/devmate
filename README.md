# DevMate

![tests](https://github.com/premraaj036-tech/devmate/actions/workflows/tests.yml/badge.svg)

An AI assistant that searches the live web, answers from your documents with page numbers,
fixes pasted code and remembers each user's chats. It runs in the browser and as an Android app.

**Live demo:** https://devmate-x38y.onrender.com
(new accounts need an invite code; the free server may take a minute to wake up)

![Chat screen](screenshots/chat.png)
![Login screen](screenshots/login.png)

## Features

- **Agent with tools** (LangChain): web search, live weather and document search
- **Your own files (RAG)**: upload PDF (also scanned), Word, Excel, PowerPoint, CSV, text or a picture (several files at once, or a whole folder on a computer), then ask
  questions and get the file name and page or sheet; each user's files are private to them.
  Scans and pictures are read with Gemini (OCR)
- **Reliability**: thumbs up / down on every answer (wrong answers can be exported and turned into tests),
  a backup model if the main one fails, and clear messages when a limit is reached
- **GitHub connector (read-only)**: a user pastes a fine-grained token they made with Read-only permissions, and
  DevMate can list their repositories, read files and read issues. It can never change anything on GitHub
- **Gmail mail agent (read-only)**: a user connects Gmail through Google's own sign-in (one permission: read), then asks
  "what mails came on 15 December?" and DevMate lists, reads and summarizes them, says what needs a reply and drafts
  replies as text. A "Read my mail as" choice (assistant, HR, teacher, manager, recruiter, support) changes the point of
  view from a fixed list. By default it only reads. With a second, optional permission it can also prepare replies and clean-ups (archive, mark read, label) that run only after the user presses Approve (the recipient of a reply is taken from the original mail, never chosen by the AI); it can never delete mail. The token is stored encrypted and disconnecting or
  deleting the account cancels it at Google. See `GMAIL_SETUP.md` for setup and for Google's review before opening it to everyone
- **Photos in chat**: paste a screenshot (Ctrl+V), drag a picture in or attach one; it shows as a small thumbnail
  you can remove, is shrunk in the browser, and the model looks at it. Click any photo to open it large and
  zoom (buttons, mouse wheel, double-tap, pinch) and move around it. Every answer has a Copy button
- **WhatsApp chats (exported by you)**: DevMate never connects to WhatsApp. You export a chat yourself (Without media),
  attach the .txt (Android) or .zip (iPhone), and ask who said what, or for a summary. Android and iPhone formats are read,
  system notices and media lines are skipped, and the upload note warns that the chat holds other people's messages
- **PDF and PowerPoint maker**: ask for a PDF or slides about a chat, a file or any topic. DevMate fills in the text,
  the layout is fixed in code (python-pptx, fpdf2), and the file appears as a download button under the answer.
  Files are private to the owner, kept 30 days and removed with the account
- **Chat feel**: replies appear as they are written, a Stop button, and voice typing
- **Accounts**: Google sign-in or username and password, private history per user, daily limit
- **Your data, your control**: password reset by email, download all your data as a readable PDF (or JSON), delete your account
  (chats, files, ratings and logins are removed), and a plain-language privacy page at `/privacy`
- **Command-line coding agent**: reads code, runs tests and writes files only after approval
- **Multi-agent mode** (LangGraph): planner, coder, tester and reviewer
- **MCP server** that exposes git and document tools

## How it works

```
Browser / Android app
        |
     FastAPI  ---- login, limits, chat history ----  Postgres (Neon)
        |
  LangChain agent (Gemini)
        |---- web_search       (Tavily)
        |---- current_weather  (Open-Meteo)
        |---- search_docs      (the user's own file pieces + embeddings, in Postgres)
```

## Measured results

| Experiment | Result |
|---|---|
| Evaluation suite: document questions, refusals and bug fixes | 12 / 12 passed |
| Single agent on 4 coding tasks | 4 / 4, 68 s, 30 model calls |
| Planner-coder-tester-reviewer team on the same tasks | 4 / 4, 78 s, 45 model calls |
| Tool routing with Qwen2.5-0.5B, before and after LoRA fine-tuning | 21 / 40 to 37 / 40 |

### Fine-tuned router compared with Gemini

The same 40 requests and the same instructions ([script](compare_router.py), [full report](compare_router.md)).
Model: [premraaj/devmate-tool-router](https://huggingface.co/premraaj/devmate-tool-router)

| | Fine-tuned Qwen 0.5B | Gemini 3.5 Flash-Lite, not trained |
|---|---|---|
| Correct | 37 / 40 | 35 / 40 |
| Seconds per request | 0.16 on a T4 GPU | 0.59 over the internet |

A two-request gap on 40 is too small to say one model is better. All five Gemini misses were
`list_files` where the expected tool was reading or writing a file, which may be a sensible first
step for an agent. The speeds are not like for like.

On these small tasks the agent team was no more accurate than one agent, and cost more.
The test sets are small, so treat the numbers as indicators, not benchmarks.
The fine-tuned router is a separate experiment and is not used by the web app.

## Testing

`pytest` runs 177 automatic tests on every push (GitHub Actions). They use fake models, so they need no
API key: login, password reset, account deletion and privacy between users, file upload for every type, WhatsApp parsing, PDF and slide files, the Gmail connector, streaming, errors, the backup model
and the weather tool. `evals.py` is separate: it needs a real model and checks answer quality.

## Security

- The web app has no tool that reads, writes or runs files on the server, and never runs visitors' code.
- Passwords are stored as salted scrypt hashes, and login tokens as SHA-256 hashes.
- Each chat and each PDF is tied to the logged-in user, so users cannot open each other's.
- Photos sent with a message are checked on the server: at most 3, 2.5 MB each, only PNG, JPEG or WebP
  (the type is read from the bytes, not trusted from the browser), and huge requests are refused early.
- Uploads are limited: 15 MB, 10 files per user, a few uploads every 10 minutes, and zip files that
  unpack to something huge are refused.
- Password reset links are random, stored hashed, valid for 30 minutes, work once, and log every device out.
  The link address comes from a setting (`PUBLIC_URL`), never from the request, and a reset request looks the
  same whether or not the account exists.
- The GitHub token is stored encrypted (Fernet, key from `TOKEN_KEY`), is never sent back to the browser, and only
  fine-grained tokens are accepted. One function makes every GitHub request: GET only, to api.github.com only,
  redirects not followed, repository names and paths checked first. Text read from GitHub is marked as
  information, never as instructions.
- Deleting an account removes its rows from every table and its chat memory; downloads and deletions need
  the password.
- Keys are read from environment variables and are not in the repository.

## Run it yourself

Needs Python 3.11 and a Gemini API key.

```bash
pip install -r requirements.txt
export GOOGLE_API_KEY=your-key      # PowerShell: $env:GOOGLE_API_KEY="your-key"
python webapp.py                    # web app at http://localhost:8000
python devmate.py                   # command-line coding agent
python evals.py                     # evaluation suite
```

Optional environment variables:

| Name | Purpose |
|---|---|
| `DEVMATE_MODEL` | model to use |
| `TAVILY_API_KEY` | turns on web search |
| `DATABASE_URL` | Postgres; without it a local SQLite file is used |
| `APP_CODE` | invite code needed to create an account |
| `GOOGLE_CLIENT_ID` | turns on Google sign-in |
| `DAILY_LIMIT` | messages per user per day (default 50) |
| `DEVMATE_FALLBACK_MODEL` | backup model used if the main one fails |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` (`SMTP_PORT`, default 587) | email service for password reset; without them reset is off |
| `TOKEN_KEY` | a long random secret (16+ characters) that encrypts saved GitHub tokens; without it the GitHub connector is off |
| `PUBLIC_URL` | the site address used in reset links, e.g. `https://devmate-x38y.onrender.com` |
| `CONTACT_EMAIL` | contact shown on the privacy page |

## Limits and next steps

- Password reset needs an email saved on the account (older accounts can add one under Account). Up to 20 files per user. Files are limited to 15 MB because of the free server; the first 30 scanned pages of a file are read.
- Answers can be wrong; check anything important.
- Gmail in test mode must be reconnected every 7 days until Google verifies the app. Made files are text only (no pictures or charts yet). Planned: a Python Run button and memory the user controls.

Weather data by [Open-Meteo](https://open-meteo.com/).
