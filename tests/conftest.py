"""Shared test setup: test depth for generated tests, and a real server.

uv run pytest                              # quick: what CI runs on every push
FRIIS_TEST_DEPTH=deep uv run pytest        # long hunt before a release or a gate
"""

import os
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
import uvicorn
from fastapi import FastAPI
from hypothesis import settings

from friis.api.app import create_app

DEPTH = os.environ.get("FRIIS_TEST_DEPTH", "quick")
settings.register_profile("quick", max_examples=100, deadline=None)
settings.register_profile("deep", max_examples=3000, deadline=None)
settings.load_profile(DEPTH)


@dataclass
class LiveServer:
    url: str
    app: FastAPI


@pytest.fixture(scope="module")
def live_server() -> Iterator[LiveServer]:
    """uvicorn on a free local port, for what an in-process client cannot test:
    endless streams, client disconnects and load over real sockets."""
    app = create_app()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        if time.monotonic() > deadline or not thread.is_alive():
            raise RuntimeError("uvicorn did not start")
        time.sleep(0.02)
    port = server.servers[0].sockets[0].getsockname()[1]
    yield LiveServer(url=f"http://127.0.0.1:{port}", app=app)
    server.should_exit = True
    thread.join(timeout=10)
