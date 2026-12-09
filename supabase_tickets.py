import os
from datetime import datetime, timezone
from dotenv import load_dotenv
from supabase import create_client, Client
from ticket_service import TicketCreate, build_ticket_record
from email_ack import send_ticket_acknowledgment
from followup_service import handle_if_sla_followup

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_KEY")


def get_supabase_client() -> Client:
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise ValueError("Missing SUPABASE_URL or SUPABASE_KEY in .env")
    return create_client(SUPABASE_URL, SUPABASE_KEY)


def get_next_ticket_sequence(supabase: Client) -> int:
    response = (
        supabase.table("tickets")
        .select("id")
        .order("id", desc=True)
        .limit(1)
        .execute()
    )
    if response.data and len(response.data) > 0:
        return int(response.data[0]["id"]) + 1
    return 1


def _is_past_due(due_at_val) -> bool:
    if not due_at_val:
        return False
    if isinstance(due_at_val, datetime):
        due_dt = due_at_val if due_at_val.tzinfo else due_at_val.replace(tzinfo=timezone.utc)
    else:
        due_dt = datetime.fromisoformat(str(due_at_val).replace("Z", "+00:00"))
        if due_dt.tzinfo is None:
            due_dt = due_dt.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) > due_dt


def _match_and_update_existing_ticket(
    supabase: Client,
    existing_tickets: list[dict],
    subject: str,
    body: str,
) -> dict | None:
    query_text = f"{subject} {body}".strip().lower()
    if not query_text or not existing_tickets:
        return None

    # Only treat as an explicit ticket-code follow-up when the exact ticket code is present
    best_row = None
    for row in existing_tickets:
        code = (row.get("ticket_code") or "").strip()
        if code and code.lower() in query_text:
            best_row = row
            break

    if not best_row:
        return None

    breached = bool(best_row.get("sla_breached")) or _is_past_due(best_row.get("due_at"))
    entry = f"[{subject}] {body}".strip()
    existing_note = (best_row.get("followup_note") or "").strip()
    updated_note = f"{existing_note}\n---\n{entry}" if existing_note else entry

    update_payload = {
        "sla_breached": breached,
        "followup_note": updated_note,
    }
    res = (
        supabase.table("tickets")
        .update(update_payload)
        .eq("id", best_row["id"])
        .execute()
    )
    if res.data:
        return res.data[0]
    return {**best_row, **update_payload}


def create_ticket_and_acknowledge(payload: TicketCreate) -> dict:
    supabase = get_supabase_client()
    seq_number = get_next_ticket_sequence(supabase)
    ticket_record = build_ticket_record(payload, seq_number)

    sender_email = ticket_record.get("sender_email") or getattr(payload, "sender_email", "")
    subject = ticket_record.get("subject") or getattr(payload, "subject", "")
    body = ticket_record.get("body") or getattr(payload, "body", "")

    existing_tickets = supabase.table("tickets").select("*").execute().data or []

    # 1. Check exact ticket_code mention first so explicit follow-ups update in-place
    updated_ticket = _match_and_update_existing_ticket(
        supabase,
        existing_tickets,
        subject,
        body,
    )
    if updated_ticket:
        print(f"Updated existing ticket {updated_ticket.get('ticket_code')} via explicit code match.")
        return {
            "ticket": updated_ticket,
            "acknowledgment_sent": False,
            "sla_followup_updated": True,
        }

    # 2. Check SLA follow-up only when subject/body signals a follow-up or reply
    text_lower = f"{subject} {body}".lower()
    if any(token in text_lower for token in ("follow up", "follow-up", "followup", "re:")):
        breached_ticket = handle_if_sla_followup(
            supabase,
            existing_tickets,
            sender_email,
            subject,
            body,
        )
        if breached_ticket:
            print(f"Updated existing ticket {breached_ticket.get('ticket_code')} via SLA follow-up.")
            return {
                "ticket": breached_ticket,
                "acknowledgment_sent": False,
                "sla_followup_updated": True,
            }

    # 3. Insert new ticket into Supabase `tickets` table
    try:
        insert_response = supabase.table("tickets").insert(ticket_record).execute()
    except Exception as exc:
        print(f"ERROR inserting ticket {ticket_record.get('ticket_code')} into Supabase: {exc}")
        raise

    saved_ticket = insert_response.data[0] if insert_response.data else ticket_record
    print(f"Created new ticket {saved_ticket.get('ticket_code')} in Supabase.")

    # 4. Send automated acknowledgment email (sent email is not stored in Supabase)
    ack_sent = send_ticket_acknowledgment(
        recipient_email=saved_ticket["sender_email"],
        ticket_code=saved_ticket["ticket_code"],
        department=saved_ticket["department"],
        priority=saved_ticket["priority"],
        sla_duration=saved_ticket["sla_duration"],
        original_subject=saved_ticket.get("subject"),
    )

    return {
        "ticket": saved_ticket,
        "acknowledgment_sent": ack_sent,
    }