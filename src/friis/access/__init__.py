"""How a new account gets in when the owner has switched approval by email on (ADR-016).

Auth0's post-login Action asks FRIIS about a login that has no role at Auth0. The first
Google logins take a seat and are in at once; every later account waits, and the owner
gets an email with Approve and Deny. Whoever gets in this way has one role, the same
for all: a Chief Investment Officer in a protected view, who reads and asks and changes
nothing.

- links.py: the signed link an email carries;
- store.py: the seats and the requests (the table access_requests);
- mail.py: the two messages, and the mail service they leave through;
- desk.py: what the three API calls do with those parts.
"""

# The one role these paths can give. It is a constant: no request, no email and no link
# can name another, and a full role is given in the Auth0 dashboard only.
PROTECTED_ROLE = "cio_protected"
