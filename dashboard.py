import asyncio
import httpx
import streamlit as st

API_URL = "http://127.0.0.1:8000"

AGENTS = {
    "HR Agent A": "damusrinu123456@gmail.com",
    "HR Agent B": "damusrinu123456@gmail.com",
    "IT Agent A": "damusrinu123456@gmail.com",
    "IT Agent B": "damusrinu123456@gmail.com",
}


async def fetch_tickets(department: str | None = None, status: str | None = None) -> list[dict]:
    params = {}
    if department and department != "All":
        params["department"] = department
    if status and status != "All":
        params["status"] = status
    async with httpx.AsyncClient(timeout=15.0) as client:
        res = await client.get(f"{API_URL}/tickets", params=params)
        res.raise_for_status()
        return res.json().get("tickets", [])


async def assign_ticket(ticket_code: str, assigned_to: str, assigned_by: str) -> dict:
    payload = {"assigned_to": assigned_to, "assigned_by": assigned_by}
    async with httpx.AsyncClient(timeout=20.0) as client:
        res = await client.patch(f"{API_URL}/tickets/{ticket_code}/assign", json=payload)
        res.raise_for_status()
        return res.json()


async def update_status(ticket_code: str, status: str, updated_by: str) -> dict:
    payload = {"status": status, "updated_by": updated_by}
    async with httpx.AsyncClient(timeout=20.0) as client:
        res = await client.patch(f"{API_URL}/tickets/{ticket_code}/status", json=payload)
        res.raise_for_status()
        return res.json()


st.set_page_config(page_title="Ticket Dashboard", layout="wide")
st.title("Automated Ticket Management Dashboard")

role = st.selectbox("Select Role", ["Manager", "HR Agent", "IT Agent"])
col_f1, col_f2, col_f3, col_btn = st.columns([1, 1, 1, 1])

dept_default = "HR" if role == "HR Agent" else ("IT" if role == "IT Agent" else "All")
dept_filter = col_f1.selectbox("Department", ["All", "HR", "IT", "General"], index=["All", "HR", "IT", "General"].index(dept_default))
priority_filter = col_f2.selectbox("Priority", ["All", "High", "Medium", "Low"])
status_filter = col_f3.selectbox("Status", ["All", "Open", "In Progress", "Resolved"])
if col_btn.button("Refresh"):
    st.rerun()

tickets = asyncio.run(fetch_tickets(department=dept_filter, status=status_filter))
if priority_filter != "All":
    tickets = [t for t in tickets if (t.get("priority") or "").capitalize() == priority_filter]

for t in tickets:
    note = (t.get("followup_note") or "").strip()
    is_system_msg = note.startswith("[Re:") or "Your support request has been received and a ticket has been created." in note
    show_followup = bool(note) and not is_system_msg and t.get("status") != "Resolved"
    breach_tag = " | **SLA BREACHED (FOLLOW-UP)**" if (t.get("sla_breached") and show_followup) else ""
    followup_text = f"\n  > *Follow-up:* {note}" if show_followup else ""
    st.markdown(
        f"**{t.get('ticket_code')}** | {t.get('subject')} — "
        f"`{t.get('department')}` | `{t.get('priority')}` | **{t.get('status')}** | "
        f"Due: `{t.get('due_at')}` | Assigned: `{t.get('assigned_to') or 'Unassigned'}`{breach_tag}{followup_text}"
    )

codes = [t["ticket_code"] for t in tickets if t.get("ticket_code")]
if not codes:
    st.info("No tickets match the current filter.")
    st.stop()

if role == "Manager":
    st.subheader("Assign Ticket")
    selected_code = st.selectbox("Ticket", codes)
    agent_label = st.selectbox("Assign To", list(AGENTS.keys()))
    assigned_by = st.text_input("Assigned By", value="Manager")
    if st.button("Assign"):
        result = asyncio.run(assign_ticket(selected_code, AGENTS[agent_label], assigned_by))
        st.success(f"{selected_code} assigned ({agent_label}).")
        st.json(result)
else:
    st.subheader("Update Ticket Status")
    selected_code = st.selectbox("Ticket", codes)
    new_status = st.selectbox("New Status", ["Open", "In Progress", "Resolved"])
    default_agent = "HR Agent A" if role == "HR Agent" else "IT Agent A"
    updated_by = st.text_input("Updated By", value=default_agent)
    if st.button("Update Status"):
        result = asyncio.run(update_status(selected_code, new_status, updated_by))
        st.success(f"{selected_code} updated to {new_status}.")
        st.json(result)