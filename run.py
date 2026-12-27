"""Start the whole app with one command:  python run.py

It starts three programs and keeps them together: the HR API (port 8001), the agent (port 8002)
and the web app (port 8501, or the PORT variable). Ctrl+C stops all three. The same file runs on
your computer and inside the container behind the live link.
"""

import os
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"


def wait_for(url: str, process: subprocess.Popen, seconds: int = 90) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise SystemExit(f"A service stopped while starting (exit code {process.returncode}). See the lines above.")
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except OSError:
            time.sleep(0.3)
    raise SystemExit(f"{url} did not answer within {seconds} seconds.")


def main() -> None:
    if sys.version_info < (3, 12):
        raise SystemExit("This app needs Python 3.12 or newer.")
    sys.path.insert(0, str(SRC))
    from common.settings import get_settings

    settings = get_settings()
    own_token = settings.hr_api_token if "hr_api_token" in settings.model_fields_set else ""
    host, port = os.environ.get("HOST", "127.0.0.1"), os.environ.get("PORT", "8501")
    env = {
        **os.environ,
        "PYTHONPATH": str(SRC),
        "HR_API_URL": "http://127.0.0.1:8001",
        "AGENT_URL": "http://127.0.0.1:8002",
        # Your own token from .env, or a fresh secret on every start.
        "HR_API_TOKEN": os.environ.get("HR_API_TOKEN") or own_token or secrets.token_urlsafe(32),
    }
    uvicorn = [sys.executable, "-m", "uvicorn", "--host", "127.0.0.1", "--no-access-log"]
    services = [
        ("HR API", [*uvicorn, "hr_api.main:app", "--port", "8001"], "http://127.0.0.1:8001/health"),
        ("Agent", [*uvicorn, "agent.main:app", "--port", "8002"], "http://127.0.0.1:8002/health"),
        (
            "Web app",
            [sys.executable, "-m", "streamlit", "run", str(SRC / "ui" / "app.py"),
             "--server.address", host, "--server.port", port],
            f"http://127.0.0.1:{port}/_stcore/health",
        ),
    ]  # fmt: skip
    running: list[subprocess.Popen] = []
    try:
        for name, command, health in services:
            print(f"Starting {name}...", flush=True)
            process = subprocess.Popen(command, cwd=ROOT, env=env)
            running.append(process)
            wait_for(health, process)
        from agent.llm import model_name

        print(f"\nReady. Open http://localhost:{port}   (language model: {model_name(settings)})\n", flush=True)
        while all(process.poll() is None for process in running):
            time.sleep(1)
        raise SystemExit("A service stopped, so the app is shutting down.")
    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        for process in running:
            process.terminate()
        for process in running:
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    import signal

    # Containers are stopped with SIGTERM. Treat it like Ctrl+C.
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    main()
