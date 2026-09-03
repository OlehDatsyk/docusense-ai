# DocuSense AI - Full Setup & Usage Instructions

This guide assumes no prior experience running a Python web app. Follow the
sections in order the first time.

---

## 1. What DocuSense AI does

DocuSense AI lets you upload a document (invoice, receipt, contract, CV,
report, policy, letter, form, and more) and automatically:

- extracts its text (using OCR if it's a scanned image or PDF)
- classifies what type of document it is
- pulls out entities (people, organizations, dates, emails, amounts...)
- pulls out document-type-specific fields (invoice number, total, due date...)
- detects tables where practical
- (with an AI provider configured) generates a summary, risk notes, action
  items, and lets you ask questions about the document or compare two
  documents

It keeps working - extraction, classification, entities, fields - even
without any AI provider configured. AI adds summaries, Q&A, risk analysis,
and comparison narrative on top.

## 2. Software requirements

- **Python 3.10 or newer**
- A code editor - **Visual Studio Code** is recommended
- (Optional, for OCR on scanned documents/images) **Tesseract OCR**
- (Optional) **Google Chrome** - the Windows start script prefers it

## 3. Installing Python

**Windows:** Download the installer from
https://www.python.org/downloads/ - during installation, **check the box
"Add Python to PATH"** before clicking Install.

**macOS:** Download from https://www.python.org/downloads/ or run
`brew install python3` if you have Homebrew.

Verify it worked by opening a terminal (Command Prompt/PowerShell on
Windows, Terminal on macOS) and running:
```
python --version      (Windows)
python3 --version     (macOS)
```

## 4. Opening the project in VS Code

1. Unzip the DocuSense AI project folder somewhere convenient (e.g.
   `Documents\DocuSense AI` on Windows, `~/Documents/DocuSense AI` on Mac).
2. Open VS Code -> File -> Open Folder... -> select the `docusense-ai` folder.
3. Open a terminal inside VS Code: Terminal -> New Terminal.

## 5. Creating your `.env` file

DocuSense AI reads configuration (including API keys) from a file named
`.env` in the project root. It is **not** included in the project (it's
excluded from version control on purpose) - copy the template:

- Windows (PowerShell): `copy .env.example .env`
- macOS/Linux: `cp .env.example .env`

Both start scripts (`Start App.bat` / `Start App (Mac).command`) do this
automatically for you if `.env` doesn't exist yet.

## 6. Adding your OpenAI API key

1. Get a key from https://platform.openai.com/api-keys
2. Open `.env` in VS Code.
3. Set: `OPENAI_API_KEY=sk-...your-key...`
4. Save the file.

## 7. Adding your Claude (Anthropic) API key

1. Get a key from https://console.anthropic.com/
2. In `.env`, set: `ANTHROPIC_API_KEY=sk-ant-...your-key...`

## 8. Adding your Gemini API key

1. Get a key from https://aistudio.google.com/apikey
2. In `.env`, set: `GEMINI_API_KEY=...your-key...`

**You only need ONE of the three keys for AI features to work.** More than
one enables automatic fallback between providers.

## 9. Installing dependencies

If you're not using the start scripts, do this manually:
```
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS:
source venv/bin/activate

pip install -r requirements.txt
```

## 10. OCR setup

DocuSense AI uses [Tesseract OCR](https://github.com/tesseract-ocr/tesseract)
for scanned images and scanned PDF pages. It is **optional** - the app
starts and works fine without it, it just shows "OCR engine not installed"
for documents that need it.

**Windows:** Download and run the installer from
https://github.com/UB-Mannheim/tesseract/wiki, then make sure the install
folder (e.g. `C:\Program Files\Tesseract-OCR`) is added to your system PATH.

**macOS:** `brew install tesseract`

**Linux:** `sudo apt-get install tesseract-ocr`

Restart your terminal (and the app) after installing so the new PATH entry
is picked up.

## 11. Running manually

```
uvicorn app:app --host 127.0.0.1 --port 8000 --reload
```
Then open http://localhost:8000 in your browser.

## 12. Running `Start App.bat` (Windows)

Double-click `Start App.bat` in the project folder. It will:
1. Switch to the project folder automatically.
2. Verify `app.py` and `requirements.txt` exist.
3. Verify Python is installed.
4. Create (or repair) a virtual environment named `venv`.
5. Install/upgrade dependencies.
6. Create `.env` from `.env.example` if missing, and remind you to add an
   API key.
7. Start the server in its own window (so you can see live logs).
8. Wait for the server to answer `/api/health`.
9. Open the app in Chrome (or your default browser).

If something fails, the window will explain the problem and pause so you
can read it.

## 13. Running `Start App (Mac).command` (macOS)

First, make it executable (one-time step):
```
chmod +x "Start App (Mac).command"
```
Then double-click it in Finder, or run `./"Start App (Mac).command"` from
Terminal. It performs the same steps as the Windows script, then keeps
running in the foreground - press `Ctrl+C` to stop the server.

> If macOS shows a security warning about an unidentified developer, go to
> System Settings -> Privacy & Security and allow it, or right-click the
> file and choose "Open".

## 14. Uploading documents

Go to the **Upload** page, drag a file in (or click to browse), pick an AI
provider (or leave it on **Automatic**), and click **Upload & Process**.
You'll see a live progress indicator: Uploading -> Extracting -> OCR (if
needed) -> Analyzing -> Completed. Tiny fictional sample documents are in
`data/sample_docs/` if you want something to try immediately.

## 15. Extracting fields

Every processed document automatically gets document-type-specific fields
(e.g. Invoice Number, Total, Due Date for invoices). View them on the
document's **Fields** tab, or use the standalone **Extract** page to select
any document and re-run extraction after making changes.

## 16. Understanding OCR

If a PDF page or image has no selectable text layer, DocuSense AI
automatically renders it as an image and runs Tesseract OCR on it. The
document's **OCR used** badge shows when this happened. If Tesseract isn't
installed, the affected pages are marked with a clear message instead of
silently failing.

## 17. Comparing documents

Go to **Compare**, pick Document A and Document B (both must be fully
processed), choose a provider, and click **Compare Documents**. You'll get
a text-level similarity score, changed dates/financial values, added/removed
sections, and (with AI configured) a narrative summary of changes and
changed obligations.

## 18. Asking document questions

Go to **Document Q&A**, pick a document, type a question, and click **Ask**.
Answers are grounded strictly in the document's extracted text - if the
answer isn't there, DocuSense says so rather than guessing.

## 19. Exporting data

From a document's detail page (or the **Reports** page) you can export:
- **JSON** - the full structured analysis
- **CSV** - fields and entities in spreadsheet form
- **Markdown** - a formatted report
- Individual **tables** as CSV from the Tables tab

## 20. Using AI provider selection

Every AI action (Analyze, Q&A, Compare) lets you choose a specific provider
or **Automatic**. Automatic tries `PRIMARY_AI_PROVIDER` first, then the
other two configured providers in order, until one succeeds.

## 21. Testing fallback

Go to **AI Providers** and click **Test** on each one (or **Test All**).
Configured providers that succeed show latency; unconfigured ones clearly
say so. To see live fallback in action, configure two providers, then
temporarily set one API key to an invalid value and run an analysis with
provider = Automatic - you'll see a message like *"OpenAI unavailable -
switched to Claude."*

## 22. Troubleshooting

| Problem | What to check |
|---|---|
| `Start App.bat` says Python not found | Reinstall Python and check "Add to PATH" |
| Dependencies fail to install | Check your internet connection; try `pip install -r requirements.txt` manually to see the real error |
| Server starts but browser shows nothing | Make sure nothing else is using port 8000; check the server log window for errors |
| "OCR engine not installed" | Install Tesseract (see step 10) and restart the app |
| AI analysis says "No AI provider is configured" | Add at least one API key to `.env` and restart the app |
| Upload rejected with "File type not supported" | Only .pdf, .docx, .txt, .md, .csv, .json, .png, .jpg, .jpeg are allowed |
| Upload rejected with "File exceeds the maximum allowed size" | Raise `MAX_UPLOAD_MB` in `.env`, or use a smaller file |

## 23. GitHub upload

```
git init
git add .
git commit -m "Initial commit: DocuSense AI"
git branch -M main
git remote add origin <your-repo-url>
git push -u origin main
```
Your `.env`, `venv/`, uploaded documents, and the local database are already
excluded via `.gitignore` - double check `git status` doesn't show any of
them before committing.

## 24. Render deployment

1. Push the project to GitHub (see above).
2. In Render, click **New +** -> **Web Service** -> connect your repository.
3. Render should auto-detect `render.yaml`. If not, set manually:
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `uvicorn app:app --host 0.0.0.0 --port $PORT`
4. Deploy. Render assigns a public URL.

## 25. Render environment variables

In the Render dashboard -> your service -> **Environment**, add whichever of
these you need:
```
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
GEMINI_API_KEY=...
PRIMARY_AI_PROVIDER=openai
MAX_UPLOAD_MB=10
DATABASE_URL=...   (optional - PostgreSQL connection string)
```
Never commit real keys to `render.yaml` or any file in the repository.

## 26. Render storage limitations

Render's local filesystem for a Web Service is **not guaranteed to persist**
across deploys/restarts on most plans. The default SQLite database and
local `data/uploads/` folder work for demos, but documents and history may
be lost on redeploy. For persistent production use, set `DATABASE_URL` to a
managed PostgreSQL instance (Render offers one), and consider adding
external object storage for uploaded files.

## 27. How to stop the server

- **Windows:** Close the "DocuSense AI - Server Logs" window, or press
  `Ctrl+C` inside it.
- **macOS:** Press `Ctrl+C` in the terminal window running the script.
- **Manual run:** Press `Ctrl+C` in the terminal running `uvicorn`.
