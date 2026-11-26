"""Users and JWT login (Task 43): who the caller is comes from a token, not a header."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import jwt
import psycopg
import pytest
from fastapi.testclient import TestClient

from friis.api.app import create_app
from friis.auth import (
    ALGORITHM,
    ISSUER,
    InvalidToken,
    hash_password,
    issue_token,
    read_token,
    verify_password,
)
from friis.schemas import Role
from friis.settings import Settings

SECRET = "test-signing-key-" + "x" * 32
PASSWORD = "a long enough password"
V1 = "/api/v1"


# ---- Passwords and tokens -------------------------------------------------------------


def test_a_password_is_stored_salted_and_checked_in_constant_time():
    first, second = hash_password(PASSWORD), hash_password(PASSWORD)
    assert first != second and first.startswith("scrypt$")  # a new salt each time
    assert verify_password(PASSWORD, first) and not verify_password("another password!", first)
    assert not verify_password(PASSWORD, "not a hash") and not verify_password(PASSWORD, "")


def test_a_short_password_is_refused():
    with pytest.raises(ValueError, match="at least 12"):
        hash_password("too short")


def test_a_token_names_the_user_and_role_and_nothing_else_is_trusted():
    token, seconds = issue_token("u-1", "pm@example.com", Role.PORTFOLIO_MANAGER, SECRET, 30)
    caller = read_token(token, SECRET)
    assert (caller.user_id, caller.role, caller.email, seconds) == (
        "u-1",
        Role.PORTFOLIO_MANAGER,
        "pm@example.com",
        1800,
    )
    with pytest.raises(InvalidToken):
        read_token(token, "another-signing-key-" + "y" * 32)  # not our key


@pytest.mark.parametrize(
    "forged",
    [
        # A caller who rewrites the role, unsigned ("none") or with a key they guess.
        lambda now: jwt.encode(
            {"iss": ISSUER, "sub": "u-1", "role": "cio", "iat": now, "exp": now + 60},
            key="",
            algorithm="none",
        ),
        lambda now: jwt.encode(
            {"iss": ISSUER, "sub": "u-1", "role": "cio", "iat": now, "exp": now + 60},
            "guessed-key-" + "z" * 32,
            algorithm=ALGORITHM,
        ),
        # Expired, from another issuer, or with no role.
        lambda now: jwt.encode(
            {"iss": ISSUER, "sub": "u-1", "role": "cio", "iat": now - 120, "exp": now - 60},
            SECRET,
            algorithm=ALGORITHM,
        ),
        lambda now: jwt.encode(
            {"iss": "elsewhere", "sub": "u-1", "role": "cio", "iat": now, "exp": now + 60},
            SECRET,
            algorithm=ALGORITHM,
        ),
        lambda now: jwt.encode(
            {"iss": ISSUER, "sub": "u-1", "iat": now, "exp": now + 60}, SECRET, algorithm=ALGORITHM
        ),
    ],
    ids=["unsigned", "wrong-key", "expired", "other-issuer", "no-role"],
)
def test_a_forged_or_stale_token_is_refused(forged):
    now = int(datetime.now(UTC).timestamp())
    with pytest.raises(InvalidToken):
        read_token(forged(now), SECRET)


def test_jwt_mode_refuses_to_start_without_a_strong_key_or_a_users_table():
    with pytest.raises(ValueError, match="FRIIS_JWT_SECRET"):
        Settings(_env_file=None, auth_mode="jwt", ticket_store="postgres", jwt_secret="short")
    with pytest.raises(ValueError, match="FRIIS_TICKET_STORE=postgres"):
        Settings(_env_file=None, auth_mode="jwt", jwt_secret=SECRET)


# ---- The API in JWT mode --------------------------------------------------------------


@pytest.fixture
def users(database_url: str) -> dict[str, str]:
    """Three users: two portfolio managers and a risk manager (email -> user ID)."""
    made = {}
    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("TRUNCATE users CASCADE")  # their threads go with them
        for email, role in [
            ("pm.one@example.com", "portfolio_manager"),
            ("pm.two@example.com", "portfolio_manager"),
            ("risk@example.com", "risk_manager"),
        ]:
            row = conn.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, %s)"
                " RETURNING user_id::text",
                (email, hash_password(PASSWORD), role),
            ).fetchone()
            assert row is not None
            made[email] = row[0]
    return made


@pytest.fixture
def client(database_url: str, users: dict[str, str]) -> Iterator[TestClient]:
    settings = Settings(
        _env_file=None,
        auth_mode="jwt",
        jwt_secret=SECRET,
        ticket_store="postgres",
        database_url=database_url,
    )
    with TestClient(create_app(settings)) as c:
        yield c


def login(client: TestClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post(f"{V1}/auth/token", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_login_returns_a_token_for_the_users_role_and_records_the_login(client, database_url):
    response = client.post(
        f"{V1}/auth/token", json={"email": "Risk@Example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    body = response.json()
    assert (body["token_type"], body["role"], body["expires_in"]) == (
        "bearer",
        "risk_manager",
        1800,
    )
    with psycopg.connect(database_url) as conn:
        row = conn.execute(
            "SELECT last_login_at FROM users WHERE email = 'risk@example.com'"
        ).fetchone()
    assert row is not None and row[0] is not None


@pytest.mark.parametrize(
    ("email", "password"),
    [("risk@example.com", "the wrong password"), ("nobody@example.com", PASSWORD)],
    ids=["wrong-password", "unknown-email"],
)
def test_a_failed_login_says_the_same_thing_whichever_part_was_wrong(client, email, password):
    response = client.post(f"{V1}/auth/token", json={"email": email, "password": password})
    assert response.status_code == 401
    assert response.json()["detail"] == "Wrong email or password."
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_without_a_token_nothing_secured_answers_and_the_role_header_is_ignored(client):
    assert client.get(f"{V1}/escalations").status_code == 401
    # In header mode this header would make the caller a CIO; in JWT mode it is ignored.
    assert client.get(f"{V1}/escalations", headers={"X-FRIIS-Role": "cio"}).status_code == 401
    expired = jwt.encode(
        {
            "iss": ISSUER,
            "sub": "u",
            "role": "cio",
            "iat": datetime.now(UTC) - timedelta(hours=2),
            "exp": datetime.now(UTC) - timedelta(hours=1),
        },
        SECRET,
        algorithm=ALGORITHM,
    )
    response = client.get(f"{V1}/escalations", headers={"Authorization": f"Bearer {expired}"})
    assert response.status_code == 401 and "log in again" in response.json()["detail"]


def test_the_role_comes_from_the_token(client):
    pm = login(client, "pm.one@example.com")
    assert client.get(f"{V1}/escalations", headers=pm).status_code == 403
    pm_claiming_cio = pm | {"X-FRIIS-Role": "cio"}
    assert client.get(f"{V1}/escalations", headers=pm_claiming_cio).status_code == 403
    risk = login(client, "risk@example.com")
    assert client.get(f"{V1}/escalations", headers=risk).status_code == 200


def test_a_thread_is_read_and_continued_only_by_its_owner_or_a_reviewer(client):
    """Review log F42: before login, any role could read any thread."""
    one, two = login(client, "pm.one@example.com"), login(client, "pm.two@example.com")
    risk = login(client, "risk@example.com")
    question = {"question": "What is the maximum drawdown?", "thread_id": "f42-thread"}
    assert client.post(f"{V1}/queries", json=question, headers=one).status_code == 200

    assert client.get(f"{V1}/threads/f42-thread", headers=one).status_code == 200
    hidden = client.get(f"{V1}/threads/f42-thread", headers=two)
    assert hidden.status_code == 404  # as if it did not exist: its existence is not told
    assert client.get(f"{V1}/threads/f42-thread", headers=risk).status_code == 200  # reviewer

    joined = client.post(f"{V1}/queries", json=question, headers=two)
    assert joined.status_code == 403 and "another user" in joined.json()["detail"]
    turns = client.get(f"{V1}/threads/f42-thread", headers=one).json()["turns"]
    assert len(turns) == 2  # the owner's question and its answer; nothing from the other


def test_an_administrator_creates_a_user_from_the_command_line(database_url, monkeypatch, capsys):
    from friis.auth.__main__ import main
    from friis.settings import get_settings

    with psycopg.connect(database_url, autocommit=True) as conn:
        conn.execute("TRUNCATE users CASCADE")
    monkeypatch.setenv("FRIIS_DATABASE_URL", database_url)
    monkeypatch.delenv("FRIIS_FALLBACK_DATABASE_URL", raising=False)
    monkeypatch.setenv("FRIIS_NEW_USER_PASSWORD", PASSWORD)  # never a command-line argument
    get_settings.cache_clear()
    try:
        args = ["create-user", "--email", " CIO@Example.com ", "--role", "cio"]
        assert main(args) == 0
        assert main(args) == 1  # the same email twice
        monkeypatch.setenv("FRIIS_NEW_USER_PASSWORD", "short")
        assert main(["create-user", "--email", "x@example.com", "--role", "cio"]) == 2
    finally:
        get_settings.cache_clear()
    out = capsys.readouterr()
    assert "created cio cio@example.com" in out.out and "already exists" in out.err
    with psycopg.connect(database_url) as conn:
        row = conn.execute("SELECT role, password_hash FROM users").fetchone()
    assert row is not None and row[0] == "cio" and verify_password(PASSWORD, row[1])


# ---- The access matrix in JWT mode (SLO 13) ---------------------------------------------


def test_the_access_matrix_holds_with_the_role_taken_from_a_login(client, database_url):
    """tests/test_access_matrix.py's rules, with each role signed in instead of claimed."""
    from test_access_matrix import ACCESS, SECURED, call

    with psycopg.connect(database_url, autocommit=True) as conn:
        for role in ("compliance_officer", "cio"):
            conn.execute(
                "INSERT INTO users (email, password_hash, role) VALUES (%s, %s, %s)",
                (f"{role}@example.com", hash_password(PASSWORD), role),
            )
    tokens = {
        Role.PORTFOLIO_MANAGER: login(client, "pm.one@example.com"),
        Role.RISK_MANAGER: login(client, "risk@example.com"),
        Role.COMPLIANCE_OFFICER: login(client, "compliance_officer@example.com"),
        Role.CIO: login(client, "cio@example.com"),
    }
    violations, checks = [], 0
    for op, method, url in SECURED:
        checks += 1
        if call(client, op, method, url, None) != 401:  # no token at all
            violations.append((op, "no token"))
        for role, headers in tokens.items():
            checks += 1
            status = call(client, op, method, url, None, headers)
            if status == 401 or (role in ACCESS[op]) == (status == 403):
                violations.append((op, role.value, status))
    assert violations == [] and checks == 70  # 14 secured operations x (4 roles + no token)
