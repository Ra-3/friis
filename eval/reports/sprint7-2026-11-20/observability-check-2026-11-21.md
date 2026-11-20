# Task 42: observability validation (Nov 21, 2026)

`scripts/observability_check.py` asked one question with its own request ID to
the API (`uvicorn friis.api.main:app`, a throwaway copy of the local database,
Langfuse keys set, `FRIIS_TRACE_CONTENT=0`) and checked the three signals:

```
PASS  request: HTTP 200, ID obs-22edb1106a05
PASS  request ID kept: sent obs-22edb1106a05, got obs-22edb1106a05
PASS  metric friis_http_requests_total: +2
PASS  metric friis_tool_calls_total: +1
PASS  metric friis_embedding_tokens_total: present
PASS  log spans: 9 spans; missing none
PASS  Langfuse trace: trace 7f6faaad4a5dde83997dff81aae5594f: 9 observations; missing none
all checks passed
```

- **Logs:** every graph step wrote a JSON span line under the request ID.
- **Metrics:** /metrics counted the request, the tool it called and the embedding spend.
- **Traces:** Langfuse held the trace derived from the request ID, with one
  observation per graph step, read back within 90 s.

Prometheus alert rules are checked by `make monitoring-check`; their deployment
and notifications are not yet set up (Sprint Plan row 70).
