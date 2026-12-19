"""Quick run: start the API and the optional web interface together.

    python scripts/quick_run.py [--host 127.0.0.1] [--api-port 8000] [--ui-port 8501]

Standard library only. Values in a local `.env` file are passed to both processes without
overriding variables that are already set. Press Ctrl-C to stop both.
"""

import argparse
import importlib.util
import os
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping, Sequence
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STARTUP_SECONDS = 30.0


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=value lines; blank lines, comments and empty values are skipped."""
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for line in path.read_text().splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, _, value = text.partition("=")
        value = value.strip().strip("'\"")
        if key.strip() and value:
            values[key.strip()] = value
    return values


def build_environment(file_values: Mapping[str, str], current: Mapping[str, str]) -> dict[str, str]:
    """Variables already set win over the `.env` file."""
    return {**file_values, **current}


def api_command(host: str, port: int) -> list[str]:
    return [
        sys.executable,
        "-m",
        "uvicorn",
        "claim_validator.api.main:create_default_app",
        "--factory",
        "--host",
        host,
        "--port",
        str(port),
    ]


def ui_command(host: str, port: int) -> list[str]:
    return [
        sys.executable,
        "-m",
        "streamlit",
        "run",
        str(ROOT / "ui" / "app.py"),
        "--server.address",
        host,
        "--server.port",
        str(port),
        "--server.headless",
        "true",
        "--browser.gatherUsageStats",
        "false",
    ]


def wait_for_api(url: str, process: subprocess.Popen[bytes], seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if process.poll() is not None:
            return False
        try:
            with urllib.request.urlopen(f"{url}/openapi.json", timeout=2):
                return True
        except (urllib.error.URLError, OSError):
            time.sleep(0.5)
    return False


def stop(processes: Sequence[subprocess.Popen[bytes]]) -> None:
    for process in processes:
        if process.poll() is None:
            process.terminate()
    for process in processes:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Start the API and the web interface together.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--api-port", type=int, default=8000)
    parser.add_argument("--ui-port", type=int, default=8501)
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    if importlib.util.find_spec("streamlit") is None:
        print("The web interface needs the optional extra: uv sync --extra ui", file=sys.stderr)
        return 2
    environment = build_environment(read_env_file(ROOT / ".env"), os.environ)
    api_url = f"http://{args.host}:{args.api_port}"
    environment["CLAIM_API_URL"] = api_url

    api = subprocess.Popen(api_command(args.host, args.api_port), cwd=ROOT, env=environment)
    processes = [api]
    try:
        if not wait_for_api(api_url, api, STARTUP_SECONDS):
            print("The API did not start; see the messages above.", file=sys.stderr)
            return 1
        ui = subprocess.Popen(ui_command(args.host, args.ui_port), cwd=ROOT, env=environment)
        processes.append(ui)
        print(f"\nAPI:  {api_url}  (docs: {api_url}/docs)")
        print(f"UI:   http://{args.host}:{args.ui_port}")
        print("Press Ctrl-C to stop both.\n")
        signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
        while all(process.poll() is None for process in processes):
            time.sleep(0.5)
        print("One of the processes exited; stopping the other.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nStopping.")
        return 0
    finally:
        stop(processes)


if __name__ == "__main__":
    raise SystemExit(main())
