-- 0005 · Users and JWT login (ADR-005 step 6, Tracker Task 43), and who owns a thread.
-- Stored for login only (ADR-005 "Store only what FRIIS needs"): the email, a scrypt
-- password hash, the role, and when the user was created and last logged in. No name,
-- no phone, no plain password. The owner (an administrator) creates users from the
-- command line (python -m friis.auth create-user); nobody signs themselves up.

CREATE TABLE users (
    user_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email VARCHAR(254) NOT NULL UNIQUE CHECK (email = lower(email) AND email LIKE '_%@_%'),
    password_hash TEXT NOT NULL CHECK (password_hash LIKE 'scrypt$%'),
    role VARCHAR(30) NOT NULL
        CHECK (role IN ('portfolio_manager', 'risk_manager', 'compliance_officer', 'cio')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_login_at TIMESTAMPTZ
);

-- Review log F42: a thread belongs to the user who started it. Turns written without
-- login (FRIIS_AUTH_MODE=header, development) have no owner.
ALTER TABLE conversation_turns
    ADD COLUMN owner_id UUID REFERENCES users (user_id) ON DELETE SET NULL;
