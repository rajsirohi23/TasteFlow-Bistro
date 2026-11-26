# Free AI for TasteFlow with Ollama (no API key, no cost)

Ollama runs an AI model **on your own computer**. TasteFlow talks to it locally, so nothing is paid and
your guests' messages never leave your machine. Everything else in this project is also free (see the table at the end).

## 1. Install Ollama (once)
- **macOS:** download the app from https://ollama.com/download and open it (a llama icon appears in the menu bar), **or** `brew install ollama` then run `ollama serve` in a terminal and leave it open.
- **Windows:** download the installer from https://ollama.com/download and run it.
- **Linux:** `curl -fsSL https://ollama.com/install.sh | sh`

## 2. Download a model (once, needs internet and some disk space)
```bash
ollama pull qwen2.5:3b
```
`qwen2.5:3b` is small (about 2 GB), runs on most laptops with 8 GB RAM and handles Hindi/Hinglish reasonably.
Other choices (check https://ollama.com/library for current names and sizes):

| Model | Good for | Needs roughly |
|---|---|---|
| `qwen2.5:3b` | a good start, fast, multilingual | 8 GB RAM |
| `llama3.2:3b` | fast, English-leaning | 8 GB RAM |
| `qwen2.5:7b` | noticeably better understanding, slower | 16 GB RAM |

Quick check that Ollama works on its own:  `ollama run qwen2.5:3b "say hello in Hindi"`  (type `/bye` to leave).

## 3. Tell TasteFlow to use it
Open `backend/.env` (copy `.env.example` to `.env` if you haven't) and add:
```
LLM_PROVIDER=ollama
LLM_MODEL=qwen2.5:3b
```
That is all. No key is needed. Optional lines:
```
LLM_MODE=fallback      # default for Ollama: the fast rule engine answers first, the model is asked only when the rules are unsure
# LLM_MODE=always      # the model reads EVERY message first (smarter, but slower on a laptop)
LLM_TIMEOUT=90         # seconds to wait; raise it (e.g. 180) if the first answer is slow while the model loads
# LLM_BASE_URL=http://localhost:11434   # only if Ollama runs on another computer or port
```
Restart the backend (`Ctrl+C`, then `uvicorn main:app --reload`).

## 4. Check that it works
Sign in as owner -> **AI Lab** -> press **"Test my AI connection"**. You should see "✓ Connected".
If not, the page tells you what to do (start Ollama, pull the model, wait for loading ...).
Then press **"Measure my model on 15 sentences"** to see how accurate YOUR model is on the labelled test sentences
(it also shows seconds per message). Use that number, not guesses, to choose between models and modes.

In the chat, the badge under the input shows **🧠 Smart mode** when the model answered and **⚙ Offline mode** when the rule engine did.

## How it works (simple English, good for your viva)
1. A guest or the owner types or speaks a message (English, हिन्दी, Hinglish).
2. The fast **rule engine** tries first (about 80% of fresh messages in our tests).
3. If it is unsure, or if `LLM_MODE=always`, **Ollama** turns the message into a structured plan (a JSON list of actions).
4. The backend **checks every field** (real dish ids, sensible numbers, owner-only actions need the owner) and runs it with the same safe code as before.
5. The model **never** sets prices, totals, stock or order status, and owner changes always ask "yes/no" first.
6. If Ollama is off, slow or confused, the rule engine answers instead. Nothing breaks.

## Honest limits
- Small local models make mistakes. They are weaker than paid cloud models. Measure with the AI Lab button.
- The first message after starting Ollama can take 10-60 seconds while the model loads; later ones are faster.
- In `fallback` mode, a sentence the rules *confidently misread* is not sent to the model. Try `LLM_MODE=always` if you see that.
- I could not run a real Ollama model while building this (no access in my environment). The request format, validation, hybrid logic and error messages are tested with a simulated Ollama server, so please run the AI Lab test on your machine and tell me what you see.

## Everything is free
| Part | Free option used |
|---|---|
| Language understanding | Rule engine (built in) + **Ollama** (local) |
| Database | SQLite (a file) |
| Backend / frontend | Python, FastAPI, plain HTML/CSS/JS |
| Voice input | Your browser's speech recognition (Chrome/Edge; Chrome uses Google's free online service, so it needs internet) |
| Voice output | Your system's built-in voices |
| Charts | Hand-drawn SVG (no chart library or paid service) |
| Dish photos | Image links (e.g. Unsplash) or the included placeholder |
| Hosting (optional, only if you deploy) | Free tiers (e.g. Render, Vercel, GitHub Pages). Note: Ollama must run where the backend runs, so for a public demo run everything on your laptop or use the offline engine |
The old `OPENAI_API_KEY` setting is optional and unused unless you set it yourself.
