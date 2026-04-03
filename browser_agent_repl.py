#!/usr/bin/env python3
"""
Interactive Browser Agent REPL
===============================
A general-purpose AI-powered browser automation agent that accepts
natural language tasks in an interactive loop.

Uses Browser-Use + Playwright + Azure OpenAI to control a real Chrome browser.
The browser stays open between tasks so you can chain actions.

Usage:
    python browser_agent_repl.py

Commands:
    /help          Show available commands
    /screenshot    Save a screenshot of the current page
    /url           Print the current page URL
    /history       Show past tasks and results
    /schema <json> Set a Pydantic model for structured output
    /schema show   Show the current active schema
    /schema clear  Clear the schema (back to plain text)
    /quit          Close browser and exit
"""

import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime
from typing import Any, Optional

from dotenv import load_dotenv
from pydantic import BaseModel, Field, create_model

# Browser-Use imports
from browser_use import Agent, Browser

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

CDP_PORT = 9222
SCREENSHOT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "screenshots")


def load_config() -> dict:
    """Load environment variables for Azure OpenAI."""
    load_dotenv()

    # Support both Azure OpenAI direct and Azure AI Foundry env var names
    config = {
        "deployment": (
            os.getenv("AZURE_OPENAI_CHAT_DEPLOYMENT_NAME")
            or os.getenv("AZURE_AI_MODEL_DEPLOYMENT_NAME")
        ),
        "endpoint": (
            os.getenv("AZURE_OPENAI_ENDPOINT")
            or os.getenv("AZURE_AI_PROJECT_ENDPOINT")
        ),
        "api_key": os.getenv("AZURE_OPENAI_API_KEY", ""),
        "api_version": os.getenv("AZURE_OPENAI_API_VERSION", "2024-12-01-preview"),
    }

    missing = [k for k in ("deployment", "endpoint") if not config[k]]
    if missing:
        print(f"❌ Missing environment variables for: {', '.join(missing)}")
        print("   Set AZURE_OPENAI_ENDPOINT + AZURE_OPENAI_CHAT_DEPLOYMENT_NAME")
        print("   (or AZURE_AI_PROJECT_ENDPOINT + AZURE_AI_MODEL_DEPLOYMENT_NAME)")
        sys.exit(1)

    return config


def init_llm(config: dict):
    """Initialize the Azure OpenAI LLM via Browser-Use's wrapper."""
    from browser_use import ChatAzureOpenAI

    return ChatAzureOpenAI(
        model=config["deployment"],
        azure_endpoint=config["endpoint"],
        api_key=config["api_key"],
        api_version=config["api_version"],
    )


# ---------------------------------------------------------------------------
# Chrome CDP Launcher
# ---------------------------------------------------------------------------

async def start_chrome_with_cdp(port: int = CDP_PORT) -> subprocess.Popen:
    """Start Chrome/Chromium with remote debugging enabled."""
    user_data_dir = tempfile.mkdtemp(prefix="browser_agent_")

    chrome_candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium-browser",
        "/usr/bin/chromium",
    ]

    chrome_exe = None
    for path in chrome_candidates:
        if os.path.isfile(path):
            chrome_exe = path
            break

    if not chrome_exe:
        # Try PATH lookup
        for name in ("google-chrome", "chromium-browser", "chromium", "chrome"):
            try:
                result = subprocess.run(
                    ["which", name], capture_output=True, text=True
                )
                if result.returncode == 0:
                    chrome_exe = result.stdout.strip()
                    break
            except Exception:
                continue

    if not chrome_exe:
        print("❌ Chrome/Chromium not found. Install Chrome or set it on PATH.")
        sys.exit(1)

    cmd = [
        chrome_exe,
        f"--remote-debugging-port={port}",
        f"--user-data-dir={user_data_dir}",
        "--no-first-run",
        "--no-default-browser-check",
        "about:blank",
    ]

    process = subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )

    # Wait for CDP to be ready
    import httpx

    for _ in range(20):
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"http://localhost:{port}/json/version", timeout=1.0
                )
                if resp.status_code == 200:
                    print(f"✅ Chrome started with CDP on port {port}")
                    return process
        except Exception:
            pass
        await asyncio.sleep(1)

    process.terminate()
    print("❌ Chrome failed to start with CDP. Check if another instance is running.")
    sys.exit(1)


# ---------------------------------------------------------------------------
# Dynamic Pydantic Model Builder
# ---------------------------------------------------------------------------

TYPE_MAP = {
    "str": (str, ...),
    "string": (str, ...),
    "int": (int, ...),
    "integer": (int, ...),
    "float": (float, ...),
    "number": (float, ...),
    "bool": (bool, ...),
    "boolean": (bool, ...),
    "str?": (Optional[str], None),
    "string?": (Optional[str], None),
    "int?": (Optional[int], None),
    "float?": (Optional[float], None),
    "bool?": (Optional[bool], None),
}


def build_model_from_schema(schema_json: str) -> type[BaseModel]:
    """
    Build a Pydantic model from a simple JSON schema.

    Example input: {"name": "str", "price": "float", "rating": "float?"}
    The '?' suffix makes a field optional (defaults to None).
    """
    raw = json.loads(schema_json)
    fields = {}
    for field_name, type_str in raw.items():
        if type_str not in TYPE_MAP:
            raise ValueError(
                f"Unknown type '{type_str}' for field '{field_name}'. "
                f"Supported: {', '.join(sorted(set(TYPE_MAP.keys())))}"
            )
        fields[field_name] = TYPE_MAP[type_str]

    return create_model("DynamicOutput", **fields)


# ---------------------------------------------------------------------------
# Session History
# ---------------------------------------------------------------------------

class HistoryEntry:
    def __init__(self, task: str, result: str, structured: Any = None):
        self.task = task
        self.result = result
        self.structured = structured
        self.timestamp = datetime.now()

    def __str__(self):
        ts = self.timestamp.strftime("%H:%M:%S")
        truncated = self.result[:120] + ("..." if len(self.result) > 120 else "")
        return f"[{ts}] {self.task}\n       → {truncated}"


# ---------------------------------------------------------------------------
# REPL Agent
# ---------------------------------------------------------------------------

class BrowserAgentREPL:
    def __init__(self):
        self.config = load_config()
        self.llm = init_llm(self.config)
        self.browser: Optional[Browser] = None
        self.chrome_process: Optional[subprocess.Popen] = None
        self.history: list[HistoryEntry] = []
        self.active_schema: Optional[type[BaseModel]] = None
        self.active_schema_json: Optional[str] = None

    async def start(self):
        """Launch Chrome and initialize Browser-Use."""
        self.chrome_process = await start_chrome_with_cdp(CDP_PORT)
        cdp_url = f"http://localhost:{CDP_PORT}"

        self.browser = Browser(
            cdp_url=cdp_url,
            keep_alive=True,
        )

        os.makedirs(SCREENSHOT_DIR, exist_ok=True)

        print()
        print("╔══════════════════════════════════════════════════╗")
        print("║       🌐 Browser Agent REPL — Ready!            ║")
        print("║                                                  ║")
        print("║  Type any task in natural language.              ║")
        print("║  The AI agent will execute it in the browser.    ║")
        print("║                                                  ║")
        print("║  Type /help for commands.                        ║")
        print("╚══════════════════════════════════════════════════╝")
        print()

    async def shutdown(self):
        """Close browser and Chrome process."""
        if self.browser:
            try:
                await self.browser.stop()
            except Exception:
                pass
        if self.chrome_process:
            try:
                self.chrome_process.terminate()
                self.chrome_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.chrome_process.kill()
                self.chrome_process.wait(timeout=5)
            except Exception:
                pass
        print("\n👋 Browser closed. Goodbye!")

    async def run_task(self, task: str) -> str:
        """Execute a natural language task in the browser."""
        agent = Agent(
            task=task,
            llm=self.llm,
            browser=self.browser,
            use_vision=True,
        )
        history = await agent.run()

        # Extract the final result text
        final = history.final_result()
        if final:
            return str(final)

        # Fall back to extracted content
        extracted = history.extracted_content()
        if extracted:
            return "\n".join(str(item) for item in extracted if item)

        return "(Agent completed but returned no text output)"

    async def run_task_structured(self, task: str, model: type[BaseModel]) -> tuple[str, Any]:
        """Execute a task and extract structured output."""
        agent = Agent(
            task=task,
            llm=self.llm,
            browser=self.browser,
            use_vision=True,
            output_model_schema=model,
        )
        history = await agent.run()

        raw = history.final_result()
        raw_str = str(raw) if raw else "(no text output)"

        structured = history.structured_output
        structured_dict = None
        if structured:
            try:
                structured_dict = structured.model_dump() if hasattr(structured, "model_dump") else dict(structured)
            except Exception:
                structured_dict = None

        return raw_str, structured_dict

    async def take_screenshot(self) -> Optional[str]:
        """Capture and save a screenshot of the current page."""
        try:
            page = await self.browser.get_current_page()
            if not page:
                print("⚠️  No pages open.")
                return None

            ts = datetime.now().strftime("%Y%m%d_%H%M%S")
            filepath = os.path.join(SCREENSHOT_DIR, f"screenshot_{ts}.png")
            await page.screenshot(path=filepath)
            print(f"📸 Screenshot saved: {filepath}")
            return filepath
        except Exception as e:
            print(f"⚠️  Screenshot failed: {e}")
            return None

    async def get_current_url(self) -> str:
        """Get the URL of the current page."""
        try:
            page = await self.browser.get_current_page()
            if not page:
                return "(no pages open)"
            return page.url
        except Exception as e:
            return f"(error: {e})"

    # -------------------------------------------------------------------
    # Command handlers
    # -------------------------------------------------------------------

    def cmd_help(self):
        print("""
┌─────────────────────────────────────────────────┐
│  Available Commands                             │
├─────────────────────────────────────────────────┤
│  /help              Show this help message      │
│  /screenshot        Save page screenshot        │
│  /url               Print current page URL      │
│  /history           Show past tasks & results   │
│  /schema <json>     Set structured output model │
│  /schema show       Show active schema          │
│  /schema clear      Clear schema (plain text)   │
│  /quit              Close browser and exit      │
├─────────────────────────────────────────────────┤
│  Anything else is sent as a task to the agent.  │
│                                                 │
│  Schema types: str, int, float, bool            │
│  Add ? for optional: str?, float?               │
│                                                 │
│  Example:                                       │
│    /schema {"title":"str","price":"float"}       │
│    Find the cheapest laptop on amazon.com        │
└─────────────────────────────────────────────────┘
""")

    def cmd_history(self):
        if not self.history:
            print("📋 No tasks executed yet.")
            return
        print(f"\n📋 Task History ({len(self.history)} tasks):")
        print("─" * 50)
        for i, entry in enumerate(self.history, 1):
            print(f"  {i}. {entry}")
        print()

    def cmd_schema(self, args: str):
        args = args.strip()
        if not args:
            print("Usage: /schema <json> | /schema show | /schema clear")
            return

        if args == "show":
            if self.active_schema:
                print(f"📐 Active schema: {self.active_schema_json}")
                fields = self.active_schema.__annotations__
                for name, typ in fields.items():
                    print(f"     {name}: {typ}")
            else:
                print("📐 No active schema (plain text mode).")
            return

        if args == "clear":
            self.active_schema = None
            self.active_schema_json = None
            print("📐 Schema cleared. Back to plain text mode.")
            return

        try:
            model = build_model_from_schema(args)
            self.active_schema = model
            self.active_schema_json = args
            print(f"📐 Schema set! Next task will extract: {args}")
        except json.JSONDecodeError as e:
            print(f"❌ Invalid JSON: {e}")
        except ValueError as e:
            print(f"❌ Schema error: {e}")

    # -------------------------------------------------------------------
    # Main REPL loop
    # -------------------------------------------------------------------

    async def repl(self):
        """Run the interactive REPL loop."""
        while True:
            try:
                schema_indicator = " 📐" if self.active_schema else ""
                user_input = await asyncio.get_event_loop().run_in_executor(
                    None, lambda: input(f"\n🌐{schema_indicator} > ")
                )
            except (EOFError, KeyboardInterrupt):
                break

            user_input = user_input.strip()
            if not user_input:
                continue

            # Handle commands
            if user_input.startswith("/"):
                cmd = user_input.split(maxsplit=1)
                command = cmd[0].lower()
                args = cmd[1] if len(cmd) > 1 else ""

                if command == "/quit" or command == "/exit":
                    break
                elif command == "/help":
                    self.cmd_help()
                elif command == "/screenshot":
                    await self.take_screenshot()
                elif command == "/url":
                    url = await self.get_current_url()
                    print(f"🔗 {url}")
                elif command == "/history":
                    self.cmd_history()
                elif command == "/schema":
                    self.cmd_schema(args)
                else:
                    print(f"❓ Unknown command: {command}. Type /help for options.")
                continue

            # Execute task
            print(f"\n⏳ Executing: {user_input}")
            print("   (watch the browser window...)\n")

            try:
                if self.active_schema:
                    raw, structured = await self.run_task_structured(
                        user_input, self.active_schema
                    )
                    print(f"\n✅ Result:\n{raw}")
                    if structured:
                        print(f"\n📐 Structured output:\n{json.dumps(structured, indent=2)}")
                    self.history.append(HistoryEntry(user_input, raw, structured))
                else:
                    result = await self.run_task(user_input)
                    print(f"\n✅ Result:\n{result}")
                    self.history.append(HistoryEntry(user_input, result))
            except Exception as e:
                error_msg = f"❌ Task failed: {e}"
                print(error_msg)
                self.history.append(HistoryEntry(user_input, error_msg))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

async def main():
    repl = BrowserAgentREPL()
    try:
        await repl.start()
        await repl.repl()
    finally:
        await repl.shutdown()


if __name__ == "__main__":
    print("🚀 Starting Browser Agent REPL...")
    print(f"   Using config from: {os.path.abspath('.env')}")
    print()

    asyncio.run(main())
