"""A conversation's history: the short-term memory of one thread (Tracker Task 18)."""

from typing import Annotated

from fastapi import APIRouter, HTTPException, Path

from friis.api.deps import AppSettings, CallerDep, MemoryDep, visitor_only
from friis.api.errors import PROBLEM_RESPONSE
from friis.auth import Caller
from friis.memory import window
from friis.schemas import REVIEWER_ROLES, ThreadHistory, ThreadTurn

router = APIRouter(tags=["threads"])


def may_read(caller: Caller, owner_id: str | None) -> bool:
    """Whose conversation a caller may read: their own, and a reviewer any. A visitor in a
    protected view holds a reviewer's role and is kept to their own all the same (ADR-021,
    F134). Header mode (development) has no users, so there is nobody to keep out."""
    own = visitor_only(caller)
    if own is not None:
        return owner_id == own
    if caller.user_id is None or caller.role in REVIEWER_ROLES:
        return True
    return owner_id == caller.user_id


@router.get(
    "/threads/{thread_id}",
    operation_id="getThread",
    summary="A conversation's history and what the next prompt will see",
    description=(
        "Every question and answer asked with this `thread_id`, oldest first. "
        "`in_prompt` and `omitted` show the memory window: the next answer sees the latest "
        "5 exchanges, cut to about 1,500 tokens, and counts the rest as omitted "
        "(docs/architecture.md, section 7). With login a thread is read only by the user "
        "who started it or a reviewer; anyone else gets 404, as if it did not exist (review "
        "log F42). A visitor in a protected view reads their own alone (ADR-021). Header mode "
        "(development) has no users, so no owner check."
    ),
    responses={404: PROBLEM_RESPONSE, 422: PROBLEM_RESPONSE},
)
async def get_thread(
    thread_id: Annotated[str, Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:-]+$")],
    memory: MemoryDep,
    settings: AppSettings,
    caller: CallerDep,
) -> ThreadHistory:
    turns = await memory.history(thread_id)
    # Another user's thread answers like a missing one: its existence is not told (F42).
    if not turns or not may_read(caller, turns[0].owner_id):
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
