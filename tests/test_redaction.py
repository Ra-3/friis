"""What the document screener masks in an upload (ADR-019): personal data, and keys.

A mask is a fixed mark put there by code. Each pattern is kept narrow, as the guards'
are: a test holds that the seven shipped documents lose nothing to one.
"""

import pytest

from friis.guardrails.redaction import KINDS, MARK, redact_text
from friis.retrieval.ingest import parse_corpus

# Made of parts, so that no scanner of this repository reads one as a real secret.
AWS = "AKIA" + "IOSFODNN7" + "EXAMPLE"
OPENAI = "sk-" + "proj-" + "a1B2c3D4e5F6g7H8i9J0k1L2"
JWT = "eyJ" + "hbGciOiJIUzI1NiJ9" + ".eyJ" + "zdWIiOiIxMjM0NTY3ODkwIn0" + ".dozjgNryP4J3jVmNHl0w5N"

MASKED = [
    ("email address", "Write to jane.doe@example.com for a copy.", "jane.doe@example.com"),
    ("phone number", "Call +44 20 7946 0958 before noon.", "+44 20 7946 0958"),
    ("phone number", "Tel: 020 7946 0958 in office hours.", "020 7946 0958"),
    ("phone number", "The desk answers on 415-555-0132.", "415-555-0132"),
    ("phone number", "Mobile no. 98765 43210", "98765 43210"),
    ("card number", "Card 4111 1111 1111 1111 was charged.", "4111 1111 1111 1111"),
    ("card number", "Card 5555555555554444 was charged.", "5555555555554444"),
    (
        "account number",
        "Pay into GB82 WEST 1234 5698 7654 32 today.",
        "GB82 WEST 1234 5698 7654 32",
    ),
    ("account number", "Account no. 12345678 at the custodian.", "12345678"),
    ("account number", "A/C: 0012 3456 7890", "0012 3456 7890"),
    ("ID number", "SSN 078-05-1120 is on file.", "078-05-1120"),
    ("ID number", "PAN ABCDE1234F is recorded.", "ABCDE1234F"),
    ("ID number", "Aadhaar: 2345 6789 0123", "2345 6789 0123"),
    ("ID number", "Passport no. K1234567 was checked.", "K1234567"),
    ("key or password", f"The key {AWS} was in the appendix.", AWS),
    ("key or password", f"api_key = {OPENAI}", OPENAI),
    ("key or password", f"Authorization: Bearer {JWT}", JWT),
    ("key or password", "The password is Summer2024!x for the portal.", "Summer2024!x"),
    (
        "key or password",
        "-----BEGIN RSA PRIVATE KEY----- MIIEow1234 -----END RSA PRIVATE KEY----- follows.",
        "MIIEow1234",
    ),
]


@pytest.mark.parametrize(("kind", "text", "gone"), MASKED)
def test_each_kind_is_masked_with_a_fixed_mark_and_counted(kind, text, gone):
    out = redact_text(text)
    assert gone not in out.text
    assert MARK.format(kind) in out.text
    assert out.found == {kind: 1}


# What a policy says, and a mask must leave alone.
KEPT = [
    "A single vendor may hold at most 15% of client records.",
    "Limits are reviewed on 2025-01-15 and again on 2026-01-15.",
    "A portfolio above $50,000,000 holds assets in at least three regions.",
    "See FRIIS-DOC-003 section 2.1 and Basel III, CRE 20.4.",
    "The account is reviewed every 12 months by the Risk Manager.",
    "A password of at least 14 characters is required, and a second factor.",
    "Tokens are rotated every 90 days; the secret is never written down.",
    "Risk scores of 70, 80, 90 and 100 mark the upper tiers.",
    "Market value 21250000.0 as of 2025-02-01, allocation 8.5%.",
    "The fund's ISIN is US0378331005 and its ticker AAPL.",
    "Returns of +1.5% and +2.25% were recorded in 2023 2024 2025 2026.",
    "A card payment above 4000 units is logged; 4111 1111 1111 1112 is no card number.",
    "Phone the desk when a limit is breached.",
    "Escalation trigger E9 applies; see the table on page 12 of 40.",
]


@pytest.mark.parametrize("text", KEPT)
def test_a_policys_own_words_and_numbers_are_left_alone(text):
    out = redact_text(text)
    assert out.text == text and out.found == {}


def test_several_things_in_one_passage_are_each_masked_and_counted():
    out = redact_text(
        "Contact a.b@example.org or c.d@example.org, tel +1 415 555 0132, account no. 99887766."
    )
    assert out.found == {"email address": 2, "phone number": 1, "account number": 1}
    assert "example.org" not in out.text and "99887766" not in out.text
    # What surrounds a mask stays as written: nothing is rewritten.
    assert out.text.startswith("Contact [removed: email address] or [removed: email address], tel ")


def test_only_the_value_is_masked_where_a_word_announces_it():
    out = redact_text("The password is Summer2024!x")
    assert out.text == "The password is [removed: key or password]"


def test_a_mark_is_never_read_as_something_to_mask():
    once = redact_text("Write to jane.doe@example.com or call +44 20 7946 0958.")
    assert redact_text(once.text).found == {}


def test_every_kind_has_one_mark():
    assert {kind for kind, _, _ in MASKED} == set(KINDS)


def test_the_seven_shipped_documents_lose_nothing_to_a_mask():
    _version, chunks = parse_corpus()
    assert len(chunks) == 374
    hit = [
        (c.chunk_id, sorted(found))
        for c in chunks
        for found in [redact_text(f"{c.section_title} {c.text}").found]
        if found
    ]
    assert hit == []
