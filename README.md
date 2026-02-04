# Cached-based LLM

A minimal, polished Tkinter desktop app that chats with an OpenAI-compatible LLM API, caches responses locally, and keeps user context + evolving insights.

## Features
- Clean multi-tab UI (Chat, Context, Insights, Settings)
- Local cache using SQLite (toggleable)
- Context + insights stored in `data/`
- Auto-insight extraction (optional)
- Environment-based configuration (no hard-coded keys)

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env with your API key

python app.py
```

## Environment Variables

- `LLM_API_KEY` (required)
- `LLM_BASE_URL` (default: `https://api.deepinfra.com/v1/openai/chat/completions`)
- `LLM_MODEL` (default: `openai/gpt-oss-120b`)
- `LLM_TIMEOUT` (default: `60`)

## Data Files

- `data/main.txt` — your context
- `data/insights.txt` — accumulated insights
- `data/cache.sqlite` — cached responses

## Notes

- Use Ctrl+Enter to send a message.
- Toggle cache or auto-insight in the Chat tab.
