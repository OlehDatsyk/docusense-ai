#!/bin/bash
# ===========================================================
# DocuSense AI - Starting Up
# AI-Powered Document Understanding & Extraction
# Was made by Oleh Datsyk
# ===========================================================
set -u

echo "================================================"
echo "DocuSense AI - Starting Up"
echo "AI-Powered Document Understanding & Extraction"
echo "Was made by Oleh Datsyk"
echo "================================================"
echo

# ---------------------------------------------------------------
# 1. Move to this script's own directory.
# ---------------------------------------------------------------
cd "$(cd "$(dirname "$0")" && pwd)" || { echo "ERROR: could not determine script directory."; read -r -p "Press Enter to exit..."; exit 1; }
echo "[1/13] Working directory: $(pwd)"

# ---------------------------------------------------------------
# 2. Confirm this looks like the DocuSense AI project folder.
# ---------------------------------------------------------------
if [ ! -f "app.py" ]; then
  echo
  echo "ERROR: app.py was not found in this folder."
  echo "Make sure 'Start App (Mac).command' is inside the DocuSense AI project folder."
  echo
  read -r -p "Press Enter to exit..."
  exit 1
fi
echo "[2/13] Found app.py"

if [ ! -f "requirements.txt" ]; then
  echo
  echo "ERROR: requirements.txt was not found in this folder."
  echo
  read -r -p "Press Enter to exit..."
  exit 1
fi
echo "[3/13] Found requirements.txt"

# ---------------------------------------------------------------
# 3. Check python3 is installed.
# ---------------------------------------------------------------
if ! command -v python3 >/dev/null 2>&1; then
  echo
  echo "ERROR: python3 was not found."
  echo "Install Python 3.10+ from https://www.python.org/downloads/ or 'brew install python3'."
  echo
  read -r -p "Press Enter to exit..."
  exit 1
fi
echo "[4/13] Python found: $(python3 --version)"

# ---------------------------------------------------------------
# 4. Create/rebuild the virtual environment if missing or broken.
# ---------------------------------------------------------------
NEED_NEW_VENV=0
if [ ! -f "venv/bin/python" ]; then
  NEED_NEW_VENV=1
else
  if ! "venv/bin/python" -c "import sys" >/dev/null 2>&1; then
    NEED_NEW_VENV=1
  fi
fi

if [ "$NEED_NEW_VENV" -eq 1 ]; then
  echo "[5/13] Existing virtual environment missing or broken - recreating it..."
  rm -rf venv
  python3 -m venv venv
  if [ $? -ne 0 ]; then
    echo "ERROR: Failed to create the virtual environment."
    read -r -p "Press Enter to exit..."
    exit 1
  fi
else
  echo "[5/13] Existing virtual environment looks OK."
fi

# ---------------------------------------------------------------
# 5. Activate the virtual environment.
# ---------------------------------------------------------------
# shellcheck disable=SC1091
source "venv/bin/activate"
echo "[6/13] Virtual environment activated."

# ---------------------------------------------------------------
# 6. Upgrade pip and install dependencies.
# ---------------------------------------------------------------
echo "[7/13] Upgrading pip..."
python -m pip install --upgrade pip >/dev/null

echo "[8/13] Installing dependencies from requirements.txt (this can take a minute)..."
pip install -r requirements.txt
if [ $? -ne 0 ]; then
  echo "ERROR: Failed to install one or more dependencies. Check your internet connection."
  read -r -p "Press Enter to exit..."
  exit 1
fi

# ---------------------------------------------------------------
# 7. Ensure a .env file exists.
# ---------------------------------------------------------------
if [ ! -f ".env" ]; then
  echo "[9/13] No .env file found - creating one from .env.example..."
  cp ".env.example" ".env"
  echo
  echo "==========================================================="
  echo "IMPORTANT: Add at least ONE of the following to your new .env file:"
  echo "  OPENAI_API_KEY=..."
  echo "  ANTHROPIC_API_KEY=..."
  echo "  GEMINI_API_KEY=..."
  echo
  echo "Document extraction, OCR and classification work without any"
  echo "AI key. AI summaries, risk analysis, Q&A and comparison need"
  echo "at least one key."
  echo "==========================================================="
  echo
else
  echo "[9/13] .env file already exists."
fi

# ---------------------------------------------------------------
# 8. Start the server in the background so we can wait/open a browser.
# ---------------------------------------------------------------
echo "[10/13] Starting DocuSense AI server..."
uvicorn app:app --host 127.0.0.1 --port 8000 --reload &
SERVER_PID=$!

cleanup() {
  echo
  echo "Stopping DocuSense AI server..."
  kill "$SERVER_PID" 2>/dev/null
}
trap cleanup EXIT INT TERM

# ---------------------------------------------------------------
# 9. Wait for the health endpoint to respond.
# ---------------------------------------------------------------
echo "[11/13] Waiting for the server to become ready..."
READY=0
for i in $(seq 1 30); do
  if curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/api/health 2>/dev/null | grep -q "200"; then
    READY=1
    break
  fi
  sleep 1
done

if [ "$READY" -eq 0 ]; then
  echo
  echo "WARNING: Could not confirm the server is ready after 30 seconds."
  echo "Check the log output above for errors. Continuing anyway..."
  echo
fi

# ---------------------------------------------------------------
# 10. Open the app in the default browser.
# ---------------------------------------------------------------
echo "[12/13] Opening DocuSense AI in your browser..."
open "http://localhost:8000" 2>/dev/null

echo "[13/13] DocuSense AI is running at http://localhost:8000"
echo
echo "Press Ctrl+C in this window to stop the server."
echo

wait "$SERVER_PID"
