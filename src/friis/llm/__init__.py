"""The LLM layer (ADR-004): one client interface, usage and cost per question.

- `client.OpenAIClient` calls gpt-5-mini (pinned snapshot) on Azure OpenAI or OpenAI,
  whichever `endpoint` finds configured (AZURE_OPENAI_* or OPENAI_API_KEY).
- `client.OfflineLLM` stands in without a key: a deterministic keyword classifier for
  A2 and no writer, so A1 composes an extractive, cited answer instead. Everything
  it produces is labelled "offline-stand-in", and costs nothing.
- `usage` counts calls, tokens and dollars per question and stops a question that
  would exceed its budget (config/agents.yaml: 8 LLM calls, $0.05), which then
  escalates (E9) instead of spending more.
"""
