# Copilot Instructions

## Project Overview

Interactive REPL for AI-powered browser automation. A single Python script (`browser_agent_repl.py`) that launches Chrome via CDP (Chrome DevTools Protocol), connects [Browser-Use](https://docs.browser-use.com/) to it, and accepts natural language tasks in a loop. The browser persists between tasks so actions can be chained.

## Setup

```bash
# Activate the existing venv
source .venv/bin/activate

# Install deps
pip install -r requirements.txt
playwright install chromium

# Run
python browser_agent_repl.py
```

Environment variables are loaded from `.env`. Required:
- `AZURE_OPENAI_ENDPOINT` (or `AZURE_AI_PROJECT_ENDPOINT`)
- `AZURE_OPENAI_CHAT_DEPLOYMENT_NAME` (or `AZURE_AI_MODEL_DEPLOYMENT_NAME`)
- `AZURE_OPENAI_API_KEY`
- `AZURE_OPENAI_API_VERSION` (defaults to `2024-12-01-preview`)

## Architecture

The REPL follows this flow:

1. **Chrome launch** — `start_chrome_with_cdp()` starts a headless-capable Chrome with `--remote-debugging-port=9222` and polls `localhost:9222/json/version` until CDP is ready.
2. **Browser-Use connection** — A `Browser(cdp_url=..., keep_alive=True)` instance connects to Chrome. The `keep_alive=True` flag is critical — it keeps the browser open between agent tasks.
3. **Task execution** — Each user input creates a new `Agent(task=..., llm=..., browser=..., use_vision=True)` that navigates, clicks, and reads the page autonomously.
4. **Structured output** — The `/schema` command builds a dynamic Pydantic model via `create_model()` from a simple JSON spec (`{"field": "type"}`). When active, agents use `output_model_schema` to return validated typed data.

## Key Conventions

- **Azure OpenAI only** — The LLM is initialized via `ChatAzureOpenAI` from `browser_use`. The code supports two env var naming schemes (Azure OpenAI direct and Azure AI Foundry).
- **Dynamic Pydantic models** — `build_model_from_schema()` maps type strings (`str`, `int`, `float`, `bool`, plus `?` suffix for optional) to Python types and builds models with `pydantic.create_model()`.
- **CDP port 9222** — Hardcoded as `CDP_PORT`. Chrome candidate paths are searched in order (macOS first, then common Linux paths, then `$PATH`).
- **Screenshots** — Saved to `screenshots/` directory relative to the script, with timestamped filenames.
- **No test suite or linter** — This is a single-script project with no automated tests or CI.
