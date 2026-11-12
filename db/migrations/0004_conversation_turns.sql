-- 0004 · Short-term memory: the turns of each conversation thread (Tracker Task 18).
-- One row per message. The prompt sees only a window of the latest turns
-- (src/friis/memory.py); rows older than the retention period are purged. Stored:
-- the question and answer text, the asking role and the request ID; nothing else.

CREATE TABLE conversation_turns (
    thread_id VARCHAR(64) NOT NULL,
    turn INTEGER NOT NULL CHECK (turn > 0),
    speaker VARCHAR(9) NOT NULL CHECK (speaker IN ('user', 'assistant')),
    text TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 8000),
    user_role VARCHAR(30),
    request_id VARCHAR(64),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (thread_id, turn)
);

CREATE INDEX conversation_turns_created_idx ON conversation_turns (created_at);
