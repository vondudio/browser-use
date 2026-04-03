# Lesson 15 — Browser Use

This lesson demonstrates AI-powered browser automation using [Browser-Use](https://docs.browser-use.com/) + Playwright + Azure OpenAI.

## What's Included

| File | Description |
|------|-------------|
| `15-browser-user.ipynb` | Guided notebook — finds the cheapest Airbnb in Stockholm |
| `browser_agent_repl.py` | Interactive REPL — send any task to a browser agent |

## Interactive Browser Agent REPL

A general-purpose browser agent you can talk to. It launches a real Chrome browser and accepts natural language tasks in a loop.

### Quick Start

```bash
# 1. Install dependencies (from repo root)
pip install browser-use langchain-openai playwright python-dotenv httpx
playwright install chromium

# 2. Set environment variables in .env
#    AZURE_OPENAI_ENDPOINT=https://...
#    AZURE_OPENAI_CHAT_DEPLOYMENT_NAME=gpt-4o
#    AZURE_OPENAI_API_KEY=...
#    AZURE_OPENAI_API_VERSION=2024-12-01-preview

# 3. Run the REPL
cd 15-browser-use
python browser_agent_repl.py
```

### Example Session

```
🚀 Starting Browser Agent REPL...

╔══════════════════════════════════════════════════╗
║       🌐 Browser Agent REPL — Ready!            ║
║  Type any task in natural language.              ║
║  Type /help for commands.                        ║
╚══════════════════════════════════════════════════╝

🌐 > Go to github.com/trending and tell me the top 3 repos today
⏳ Executing...

✅ Result:
1. user/repo-name - Description... (⭐ 1,234 stars today)
2. ...

🌐 > /screenshot
📸 Screenshot saved: screenshots/screenshot_20260321_053800.png

🌐 > /schema {"title": "str", "stars": "int", "language": "str?"}
📐 Schema set! Next task will extract structured data.

🌐 📐 > Now extract all 25 trending repos into that schema
⏳ Executing...

✅ Result:
(structured JSON output)

🌐 > /quit
👋 Browser closed. Goodbye!
```

### Commands

| Command | Description |
|---------|-------------|
| `/help` | Show available commands |
| `/screenshot` | Save a screenshot of the current page |
| `/url` | Print the current page URL |
| `/history` | Show past tasks and results |
| `/schema <json>` | Set a Pydantic model for structured extraction |
| `/schema show` | Display the active schema |
| `/schema clear` | Clear the schema (plain text mode) |
| `/quit` | Close the browser and exit |

### Structured Output

Use `/schema` to define fields the agent should extract. Types: `str`, `int`, `float`, `bool` (add `?` for optional).

```
/schema {"name": "str", "price": "float", "in_stock": "bool", "rating": "float?"}
```

The next task you send will use Browser-Use's `output_model_schema` to return typed, validated data.

### How It Works

1. **Chrome launches** with Chrome DevTools Protocol (CDP) enabled
2. **Browser-Use** connects to Chrome via CDP with `keep_alive=True`
3. **You type a task** → an `Agent` is created with your task + GPT-4 vision
4. **The agent executes** — navigating, clicking, reading the page
5. **Results are returned** — as text or structured JSON
6. **The browser stays open** — so your next task can build on the current page state
