"""The users table (migrations 0005 and 0007): one statement per operation (ADR-006, F9)."""

from dataclasses import dataclass

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from friis.schemas import Role


@dataclass(frozen=True)
class User:
    user_id: str
    email: str
    role: Role
    password_hash: str
    # The portfolio manager the user is, by the name in the data; None for everyone else.
    portfolio_manager: str | None = None


_BY_EMAIL = (
    "SELECT user_id::text, email, role, password_hash, portfolio_manager"
    " FROM users WHERE email = %s"
)
_TOUCH = "UPDATE users SET last_login_at = now() WHERE user_id = %s::uuid"
_CREATE = (
    "INSERT INTO users (email, password_hash, role, portfolio_manager)"
    " VALUES (%s, %s, %s, %s)"
    " RETURNING user_id::text, email, role, password_hash, portfolio_manager"
)


def normalise(email: str) -> str:
    return email.strip().lower()


class UserRepository:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def by_email(self, email: str) -> User | None:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(_BY_EMAIL, (normalise(email),))
            row = await cur.fetchone()
        return None if row is None else User(**(row | {"role": Role(row["role"])}))

    async def touch_login(self, user_id: str) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(_TOUCH, (user_id,))

    async def create(
        self, email: str, role: Role, password_hash: str, manages: str | None = None
    ) -> User:
        async with self._pool.connection() as conn:
            cur = await conn.cursor(row_factory=dict_row).execute(
                _CREATE, (normalise(email), password_hash, role.value, manages)
            )
            row = await cur.fetchone()
        if row is None:  # INSERT … RETURNING always returns the row it wrote
            raise RuntimeError("the user insert returned no row")
        return User(**(row | {"role": Role(row["role"])}))
