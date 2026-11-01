"""FRIIS chat UI. Run: streamlit run ui/app.py"""

import os

import httpx
import streamlit as st

API_URL = os.getenv("FRIIS_API_URL", "http://localhost:8000")


def format_reply(body: dict) -> str:
    lines = [body["answer"], f"Route: {body['route']} · Confidence: {body['confidence']:.2f}"]
    if body["citations"]:
        cited = "; ".join(f"{c['doc']} §{c['section']}" for c in body["citations"])
        lines.append(f"Sources: {cited}")
    escalation = body["escalation"]
    if escalation["required"]:
        triggers = ", ".join(escalation["triggers"])
        lines.append(f"Escalated to {escalation['assigned_to']} ({triggers})")
        if escalation.get("ticket_id"):
            lines.append(f"Ticket: {escalation['ticket_id']}")
    return "\n\n".join(lines)


st.set_page_config(page_title="FRIIS")
st.title("FRIIS")
st.caption("Advisory only. Synthetic data; not investment advice.")
role = st.sidebar.selectbox(
    "Your role", ["portfolio_manager", "risk_manager", "compliance_officer", "cio"]
)

if "history" not in st.session_state:
    st.session_state.history = []

for role, content in st.session_state.history:
    with st.chat_message(role):
        st.markdown(content)

if question := st.chat_input("Ask about portfolio risk or investment policy"):
    st.session_state.history.append(("user", question))
    with st.chat_message("user"):
        st.markdown(question)
    try:
        response = httpx.post(
            f"{API_URL}/api/v1/queries",
            json={"question": question},
            headers={"X-FRIIS-Role": role},
            timeout=30,
        )
        response.raise_for_status()
        reply = format_reply(response.json())
    except httpx.HTTPError as e:
        reply = f"Request failed: {e}"
    st.session_state.history.append(("assistant", reply))
    with st.chat_message("assistant"):
        st.markdown(reply)
