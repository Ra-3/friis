"""Where FRIIS sends its model calls: Azure OpenAI, OpenAI, or nowhere (ADR-004).

Both services take the same requests (the Responses API for gpt-5-mini, /embeddings
for text-embedding-3-small) with the key as a Bearer token. Only the address and the
name a request gives the model differ:

- Azure OpenAI, when AZURE_OPENAI_ENDPOINT and AZURE_OPENAI_API_KEY are both set: the
  resource's v1 API (<endpoint>/openai/v1), which needs no api-version. A request names
  a deployment: AZURE_OPENAI_CHAT_DEPLOYMENT and AZURE_OPENAI_EMBEDDING_DEPLOYMENT,
  which default to the names Azure gives them (gpt-5-mini, text-embedding-3-small).
- OpenAI, when only OPENAI_API_KEY is set: api.openai.com, with FRIIS's model names.
- Neither: None, and FRIIS uses its offline stand-ins.

FRIIS keeps its own model name either way (gpt-5-mini-2025-08-07), so prices, usage
and reports do not depend on what a deployment is called.
"""

import os
from dataclasses import dataclass

OPENAI_URL = "https://api.openai.com/v1"
# How long an idle connection to the model is kept. httpx's default is 5 seconds, which
# is shorter than the pause between two questions, so every call opened a new TLS
# connection (1.4 s from a laptop to another continent; found on the first live run).
KEEP_ALIVE_S = 60.0


@dataclass(frozen=True)
class Endpoint:
    base_url: str
    api_key: str
    # Azure deployment names, sent in place of FRIIS's model names; None on OpenAI.
    chat_deployment: str | None = None
    embedding_deployment: str | None = None


def endpoint_from_environment() -> Endpoint | None:
    """Azure OpenAI if configured, else OpenAI if keyed, else None (offline).

    Half an Azure configuration raises instead of quietly falling back, so a typo in
    one variable cannot leave FRIIS on the offline stand-in or on another service.
    """
    url = os.environ.get("AZURE_OPENAI_ENDPOINT", "")
    key = os.environ.get("AZURE_OPENAI_API_KEY", "")
    if url or key:
        if not (url and key):
            missing = "AZURE_OPENAI_API_KEY" if url else "AZURE_OPENAI_ENDPOINT"
            raise ValueError(f"Azure OpenAI is half configured: {missing} is not set")
        return Endpoint(
            f"{url.rstrip('/')}/openai/v1",
            key,
            os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT") or "gpt-5-mini",
            os.environ.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT") or "text-embedding-3-small",
        )
    openai_key = os.environ.get("OPENAI_API_KEY")
    return Endpoint(OPENAI_URL, openai_key) if openai_key else None
