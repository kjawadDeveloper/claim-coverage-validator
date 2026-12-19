import os
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
import uvicorn

from claim_validator.api.app import create_app
from claim_validator.config import Settings
from claim_validator.reasoning.base import CoverageReasoner
from claim_validator.storage import SqliteRepository
from tests.http_client import Client

FIXTURES = Path(__file__).parent / "fixtures"


def fixture_text(name: str) -> str:
    return (FIXTURES / name).read_text()


@dataclass
class RunningApp:
    client: Client
    repository: SqliteRepository
    settings: Settings


StartApp = Callable[..., RunningApp]


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:

    skip_anthropic = os.environ.get("RUN_ANTHROPIC_TESTS") != "1" or not os.environ.get(
        "ANTHROPIC_API_KEY"
    )
    for item in items:
        if "anthropic" in item.keywords and skip_anthropic:
            item.add_marker(
                pytest.mark.skip(
                    reason=(
                        "set RUN_ANTHROPIC_TESTS=1 and ANTHROPIC_API_KEY to run against Anthropic"
                    )
                )
            )


@pytest.fixture
def start_app(tmp_path: Path) -> Iterator[StartApp]:
    """Starts the real app on an ephemeral port; tests inject the reasoner (model client)."""
    servers: list[tuple[uvicorn.Server, threading.Thread]] = []

    def _start(
        reasoner: CoverageReasoner, max_body_bytes: int | None = None, **env: str
    ) -> RunningApp:
        settings = Settings.from_env({"CLAIM_DB_PATH": str(tmp_path / "claims.db"), **env})
        repository = SqliteRepository(settings.db_path)
        limit = {} if max_body_bytes is None else {"max_body_bytes": max_body_bytes}
        app = create_app(repository, reasoner, settings, **limit)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            if time.monotonic() > deadline:
                raise RuntimeError("test server did not start")
            time.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        servers.append((server, thread))
        return RunningApp(Client(f"http://127.0.0.1:{port}"), repository, settings)

    yield _start
    for server, thread in servers:
        server.should_exit = True
        thread.join(timeout=10)
