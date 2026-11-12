"""Task 18: short-term memory per thread, its window, and the thread endpoint."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.db.pool import make_pool
from friis.memory import InMemoryThreadMemory, PostgresThreadMemory, Turn, window
from friis.settings import Settings

PM = {"X-FRIIS-Role": "portfolio_manager"}


@pytest.fixture
def client() -> Iterator[TestClient]:
    with TestClient(create_app(Settings(_env_file=None))) as c:
        yield c


def turns(n: int, size: int = 10) -> list[Turn]:
    now = datetime.now(UTC)
    return [
        Turn("t", i, "user" if i % 2 else "assistant", "x" * size, None, None, now)
        for i in range(1, n + 1)
    ]


def test_the_window_keeps_the_latest_exchanges_within_the_character_budget():
    assert window([]) == window([], 5, 10)
    w = window(turns(14))
    assert [t.turn for t in w.turns] == list(range(5, 15)) and w.omitted == 4  # 5 exchanges
    tight = window(turns(10, size=1000), exchanges=5, max_chars=3000)
    assert [t.turn for t in tight.turns] == [8, 9, 10] and tight.omitted == 7
    assert window(turns(4), exchanges=0).turns == []


@pytest.mark.anyio
async def test_the_in_memory_store_numbers_turns_and_purges_old_ones():
    memory = InMemoryThreadMemory()
    first = await memory.append("t1", "user", "What is the Tier 4 cap?", "portfolio_manager", "r1")
    second = await memory.append("t1", "assistant", "5% of the portfolio.")
    await memory.append("t2", "user", "Another thread")
    assert (first.turn, second.turn) == (1, 2)
    assert [t.text for t in await memory.history("t1", limit=1)] == ["5% of the portfolio."]
    assert await memory.history("missing") == []
    assert await memory.purge(timedelta(days=30)) == 0
    assert await memory.purge(timedelta(seconds=-1)) == 3  # everything is older than "the future"
    assert await memory.history("t1") == []


@pytest.mark.anyio
async def test_postgres_memory_keeps_order_and_purges(clean_tickets):
    pool = make_pool(Settings(_env_file=None, database_url=clean_tickets))
    await pool.open(wait=True)
    try:
        memory = PostgresThreadMemory(pool)
        async with pool.connection() as conn:
            await conn.execute("TRUNCATE conversation_turns")
        for n in range(1, 8):
            speaker = "user" if n % 2 else "assistant"
            await memory.append("pg-thread", speaker, f"turn {n}", "cio", f"r{n}")
        latest = await memory.history("pg-thread", limit=3)
        assert [t.turn for t in latest] == [5, 6, 7] and latest[0].text == "turn 5"
        assert latest[-1].user_role == "cio" and latest[-1].request_id == "r7"
        assert await memory.purge(timedelta(days=30)) == 0
        assert await memory.purge(timedelta(seconds=-1)) == 7
    finally:
        await pool.close()


def test_a_question_with_a_thread_id_is_remembered_and_readable(client):
    body = {"question": "What is the single issuer limit?", "thread_id": "mem-1"}
    assert client.post("/api/v1/queries", headers=PM, json=body).status_code == 200
    thread = client.get("/api/v1/threads/mem-1", headers=PM)
    assert thread.status_code == 200
    data = thread.json()
    assert [t["speaker"] for t in data["turns"]] == ["user", "assistant"]
    assert data["turns"][0]["text"] == body["question"]
    assert (data["in_prompt"], data["omitted"]) == (2, 0)
    unknown = client.get("/api/v1/threads/never-asked", headers=PM)
    assert unknown.status_code == 404 and unknown.headers["content-type"].startswith(
        "application/problem+json"
    )
    assert client.get("/api/v1/threads/bad id!", headers=PM).status_code == 422


def test_a_question_without_a_thread_id_is_not_stored():
    app = create_app(Settings(_env_file=None))
    with TestClient(app) as c:
        c.post("/api/v1/queries", headers=PM, json={"question": "One-off question here?"})
    assert app.state.memory._threads == {}
