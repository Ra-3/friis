"""Load test: virtual users hammer a running FRIIS API and the latency SLO is checked.

    uv run uvicorn friis.api.main:app            # in one terminal
    uv run python scripts/load_test.py --users 50 --seconds 30

Each user loops over a weighted mix: ask a question (60%), compute a risk tier (15%),
find an approval route (15%), read the reviewer queue (10%). The report gives count,
errors and nearest-rank P50, P95 and P99 per operation. Exit code 1 means a 5xx or a
transport error happened, or the question P95 exceeded --slo-ms (SLO 4: 3,000 ms on
a single route). Until the agent graph exists this measures the API's own overhead.

Where login is on (a deployment), a development header is refused: `--login EMAIL` logs
in as that user of FRIIS's own login, with the password in FRIIS_CHECK_PASSWORD, and
every call carries the token. Use a reviewer: the mix reads the reviewer's queue. An
answer of 429 means the run itself was held back by the rate limit of the one-container
image (deploy/README.md): it is an error of the run and is not timed, because a refusal
comes back at once and would make the service look fast.
"""

import argparse
import asyncio
import math
import os
import random
import sys
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import httpx

REVIEWER = {"X-FRIIS-Role": "risk_manager"}
QUESTION = {"question": "Is the Global Growth Fund within its concentration limits?"}

Call = Callable[[httpx.AsyncClient, random.Random], Awaitable[httpx.Response]]

MIX: list[tuple[str, float, Call]] = [
    ("askQuestion", 0.60, lambda c, r: c.post("/api/v1/queries", json=QUESTION)),
    (
        "computeRiskTier",
        0.15,
        lambda c, r: c.post("/api/v1/tools/risk-tier", json={"score": r.randint(0, 100)}),
    ),
    (
        "findApprovalRoute",
        0.15,
        lambda c, r: c.post(
            "/api/v1/tools/approval-route",
            json={"score": r.randint(0, 100), "amount": r.uniform(0, 6e7)},
        ),
    ),
    (
        "listEscalations",
        0.10,
        lambda c, r: c.get("/api/v1/escalations", params={"limit": 50}, headers=REVIEWER),
    ),
]


def bearer(
    url: str, email: str | None, transport: httpx.BaseTransport | None = None
) -> dict[str, str]:
    """The header every call carries: nothing in header mode, or a token from FRIIS's own
    login for `email`, whose password is read from FRIIS_CHECK_PASSWORD."""
    if email is None:
        return {}
    with httpx.Client(base_url=url, timeout=30, transport=transport) as client:
        reply = client.post(
            "/api/v1/auth/token",
            json={"email": email, "password": os.environ.get("FRIIS_CHECK_PASSWORD", "")},
        )
        reply.raise_for_status()
        return {"Authorization": f"Bearer {reply.json()['access_token']}"}


@dataclass
class Report:
    seconds: float
    latencies_ms: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    errors: dict[str, list[str]] = field(default_factory=lambda: defaultdict(list))

    @property
    def requests(self) -> int:
        return sum(len(v) for v in self.latencies_ms.values())

    def percentile(self, operation: str, p: float) -> float | None:
        values = sorted(self.latencies_ms[operation])
        return values[math.ceil(p / 100 * len(values)) - 1] if values else None

    def table(self) -> str:
        header = f"{'operation':<20}{'count':>7}{'errors':>8}"
        rows = [header + "".join(f"{c:>9}" for c in ("p50 ms", "p95 ms", "p99 ms"))]
        for name, _, _ in MIX:
            p50, p95, p99 = (self.percentile(name, p) for p in (50, 95, 99))
            rows.append(
                f"{name:<20}{len(self.latencies_ms[name]):>7}{len(self.errors[name]):>8}"
                + "".join(f"{v:>9.1f}" if v is not None else f"{'-':>9}" for v in (p50, p95, p99))
            )
        rate = self.requests / self.seconds if self.seconds else 0.0
        rows.append(f"{self.requests} requests in {self.seconds:.1f} s ({rate:.0f}/s)")
        return "\n".join(rows)


async def run(client: httpx.AsyncClient, users: int, seconds: float, seed: int = 7) -> Report:
    """Run the mix with `users` concurrent loops for `seconds` against `client`."""
    report = Report(seconds=seconds)
    names = [name for name, _, _ in MIX]
    weights = [weight for _, weight, _ in MIX]
    calls = {name: call for name, _, call in MIX}
    deadline = time.perf_counter() + seconds

    async def user(index: int) -> None:
        rnd = random.Random(seed + index)
        while time.perf_counter() < deadline:
            name = rnd.choices(names, weights)[0]
            start = time.perf_counter()
            try:
                response = await calls[name](client, rnd)
            except httpx.HTTPError as exc:
                report.errors[name].append(type(exc).__name__)
                continue
            if response.status_code == 429:  # held back by a rate limit: not a measurement
                report.errors[name].append("429")
                continue
            report.latencies_ms[name].append((time.perf_counter() - start) * 1000)
            if response.status_code >= 500:
                report.errors[name].append(str(response.status_code))

    await asyncio.gather(*(user(i) for i in range(users)))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--users", type=int, default=50)
    parser.add_argument("--seconds", type=float, default=30.0)
    parser.add_argument("--slo-ms", type=float, default=3000.0)
    parser.add_argument("--login", help="log in as this user of FRIIS's own login (a reviewer)")
    args = parser.parse_args()
    headers = bearer(args.url, args.login)

    async def go() -> Report:
        limits = httpx.Limits(max_connections=args.users)
        async with httpx.AsyncClient(
            base_url=args.url, timeout=30, limits=limits, headers=headers
        ) as client:
            return await run(client, args.users, args.seconds)

    report = asyncio.run(go())
    print(report.table())
    p95 = report.percentile("askQuestion", 95)
    failed = any(report.errors.values()) or (p95 is not None and p95 > args.slo_ms)
    print("FAIL" if failed else "PASS", f"(askQuestion P95 {p95} ms, SLO {args.slo_ms} ms)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
