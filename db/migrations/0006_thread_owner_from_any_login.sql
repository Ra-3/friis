-- 0006 · A thread's owner is the login's subject, whoever issued the login (Nov 24).
-- With Auth0 (FRIIS_AUTH_MODE=auth0) FRIIS keeps no user row: Auth0 holds the account,
-- and a token names its user by an opaque subject ("auth0|6650a1…"). The owner of a
-- thread is therefore stored as that subject, as text: FRIIS's own user ID in jwt mode,
-- Auth0's in auth0 mode. It no longer points at the users table, so a user removed
-- there leaves threads nobody else can read (other callers still get a 404, F42).
-- One statement: the table is rewritten once.

ALTER TABLE conversation_turns
    DROP CONSTRAINT conversation_turns_owner_id_fkey,
    ALTER COLUMN owner_id TYPE VARCHAR(255) USING owner_id::text;
