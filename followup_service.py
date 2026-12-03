import re
from datetime import datetime, timezone
from typing import Any


def _parse_dt(value: Any) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def find_breached_followup_ticket(
    tickets: list[dict[str, Any]],
    sender_email: str,
    subject: str,
    body: str,
) -> dict[str, Any] | None:
    text = f"{subject} {body}".lower()
    code_match = re.search(r"\bticket-\d+\b", text, re.IGNORECASE)
    target_code = code_match.group(0).upper() if code_match else None
    now = datetime.now(timezone.utc)

    for t in tickets:
        if (t.get("status") or "").strip().lower() == "resolved":
            continue
        due_dt = _parse_dt(t.get("due_at"))
        if not due_dt or now <= due_dt:
            continue
        if target_code:
            if (t.get("ticket_code") or "").upper() == target_code:
                return t
        elif (t.get("sender_email") or "").strip().lower() == sender_email.strip().lower():
            return t
    return None

def handle_if_sla_followup(
    supabase_client: Any,
    tickets: list[dict[str, Any]],
    sender_email: str,
    subject: str,
    body: str,
    send_alert_email_fn: Any = None,
) -> dict[str, Any] | None:
    ticket = find_breached_followup_ticket(tickets, sender_email, subject, body)
    if not ticket:
        return None

    note = f"{subject}: {body}".strip()[:500]
    updated = (
        supabase_client.table("tickets")
        .update({"sla_breached": True, "followup_note": note})
        .eq("ticket_code", ticket["ticket_code"])
        .execute()
    )

    if send_alert_email_fn:
        send_alert_email_fn(
            to_email=ticket.get("assigned_to") or "damusrinu123456@gmail.com",
            subject=f"SLA Breached Follow-Up: {ticket['ticket_code']}",
            body=f"User followed up past SLA on {ticket['ticket_code']}.\n\nMessage:\n{note}",
        )

    return updated.data[0] if getattr(updated, "data", None) else {**ticket, "sla_breached": True, "followup_note": note}