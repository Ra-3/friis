-- 0008 · Who asked to get in, and the open seats (ADR-016, the owner's decision of Nov 28).
-- With approval by email on (FRIIS_ACCESS_APPROVAL=email), Auth0's Action asks FRIIS about
-- a login that has no role at Auth0. One row for each such account, and only what login
-- needs (ADR-005): Auth0's ID for the account, the address and the name the owner is
-- shown in the email, how the account logged in, and what became of it.
--   seated    one of the first Google logins: in at once, in the protected view
--   asked     waiting; the owner has an email with Approve and Deny
--   approved  let in by the owner
--   denied    refused by the owner, or removed after being let in
-- A seat's number is unique, so two logins at the same moment cannot share one, and a
-- row keeps its number when it is denied: a seat is never given back.
-- No password, no token and no role is stored: the role these rows lead to is one
-- constant in the code.

CREATE TABLE access_requests (
    subject VARCHAR(255) PRIMARY KEY CHECK (subject <> ''),
    email VARCHAR(254) NOT NULL CHECK (email <> ''),
    name VARCHAR(120) NOT NULL DEFAULT '',
    connection VARCHAR(60) NOT NULL CHECK (connection <> ''),
    state VARCHAR(10) NOT NULL CHECK (state IN ('seated', 'asked', 'approved', 'denied')),
    seat SMALLINT UNIQUE CHECK (seat >= 1),
    asked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    decided_at TIMESTAMPTZ,
    -- When the owner was sent the email about this account; NULL: not yet.
    notified_at TIMESTAMPTZ
);
