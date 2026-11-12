"""A conversation's history: the short-term memory of one thread (Tracker Task 18)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path

from friis.api.deps import AppSettings, CallerRole, MemoryDep
from friis.api.errors import PROBLEM_RESPONSE
from friis.memory import window
from friis.schemas import ThreadHistory, ThreadTurn

router = APIRouter(tags=["threads"])


@router.get(
    "/threads/{thread_id}",
    operation_id="getThread",
    summary="A conversation's history and what the next prompt will see",
    description=(
        "Every question and answer asked with this `thread_id`, oldest first. "
        "`in_prompt` and `omitted` show the memory window: the next answer sees the latest "
        "5 exchanges, cut to about 1,500 tokens, and counts the rest as omitted "
        "(docs/memory-strategy.md). Any role may read a thread until login exists; "
        "restricting it to the thread's owner and reviewers is to be completed (Task 43)."
    ),
    responses={404: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE},
)
async def get_thread(
    thread_id: Annotated[str, Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")],
    memory: MemoryDep,
    settings: AppSettings,
    role: CallerRole,
) -> ThreadHistory:
    turns = await memory.history(thread_id)
    if not turns:
        raise HTTPException(404, f"No conversation with thread_id {thread_id!r}.")
    seen = window(turns, settings.memory_window_exchanges, settings.memory_max_chars)
    return ThreadHistory(
        thread_id=thread_id,
        turns=[
            ThreadTurn(turn=t.turn, speaker=t.speaker, text=t.text, created_at=t.created_at)
            for t in turns
        ],
        in_prompt=len(seen.turns),
        omitted=seen.omitted,
    )
