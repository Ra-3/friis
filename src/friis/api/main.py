"""FastAPI app. Run: uvicorn friis.api.main:app --reload"""

from fastapi import FastAPI

from friis import __version__
from friis.escalation.triggers import EscalationFacts, evaluate
from friis.schemas import Escalation, QueryRequest, QueryResponse, Route

app = FastAPI(title="FRIIS", version=__version__)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/query", response_model=QueryResponse)
def query(request: QueryRequest) -> QueryResponse:
    # The agent graph is not built yet. Until it is, FRIIS fails closed: it
    # answers nothing and hands every question to a person (E9). Ticket
    # creation lands with the Escalation Manager (A7).
    hits = evaluate(EscalationFacts(confidence=0.0, missing_data=True))
    return QueryResponse(
        answer="FRIIS cannot answer this yet, so the question has been passed to a human analyst.",
        route=Route.ESCALATION,
        confidence=0.0,
        escalation=Escalation(
            required=True,
            triggers=[h.id for h in hits],
            assigned_to=hits[0].goes_to,
        ),
    )
