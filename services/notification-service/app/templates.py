"""Event → message rendering (BR-NOT-02..05). Pure functions over event data only."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from pydantic import BaseModel

STAFF_QUEUE = "ADJUSTERS"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def human_date(iso: str) -> str:
    """ "2026-12-01" -> "1 Dec 2026"."""
    d = date.fromisoformat(iso)
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def rupees(amount: str) -> str:
    """ "2138613.5" -> "Rs 21,38,613.50" (Indian digit grouping: lakhs, crores)."""
    whole, paise = f"{Decimal(amount):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "Rs " + ",".join([*groups, tail]) + "." + paise


@dataclass(frozen=True)
class Message:
    recipient_id: str
    title: str
    body: str
    reference_type: str
    reference_id: str


class CustomerRegistered(BaseModel):
    customer_id: str
    full_name: str


class PolicyPurchased(BaseModel):
    policy_id: str
    customer_id: str
    policy_number: str
    start_date: str
    end_date: str
    premium: str


class PolicyCancelled(BaseModel):
    policy_id: str
    customer_id: str
    reason: str


class PolicyRenewed(BaseModel):
    policy_id: str
    customer_id: str
    new_start_date: str
    new_end_date: str


class ClaimSubmitted(BaseModel):
    claim_id: str
    claim_number: str
    customer_id: str


class ClaimStatusChanged(BaseModel):
    claim_id: str
    customer_id: str
    to_status: str
    reason: str | None = None


class FraudAssessed(BaseModel):
    claim_id: str
    risk_score: float
    risk_level: str
    requires_review: bool


STATUS_WORDS = {
    "IN_REVIEW": "is being reviewed by an adjuster",
    "APPROVED": "has been approved",
    "REJECTED": "has been rejected",
    "CLOSED": "has been closed",
}


def welcome(e: CustomerRegistered) -> Message:
    return Message(
        e.customer_id,
        "Welcome to the platform",
        f"Hi {e.full_name}, your account is ready. You can now buy a motor policy.",
        "customer",
        e.customer_id,
    )


def policy_purchased(e: PolicyPurchased) -> Message:
    return Message(
        e.customer_id,
        f"Policy {e.policy_number} is active",
        f"Your policy {e.policy_number} covers you from {human_date(e.start_date)} to "
        f"{human_date(e.end_date)}. Premium paid: {rupees(e.premium)}.",
        "policy",
        e.policy_id,
    )


def policy_cancelled(e: PolicyCancelled) -> Message:
    return Message(
        e.customer_id,
        "Policy cancelled",
        f"Your policy has been cancelled. Reason: {e.reason}",
        "policy",
        e.policy_id,
    )


def policy_renewed(e: PolicyRenewed) -> Message:
    return Message(
        e.customer_id,
        "Policy renewed",
        f"Your policy has been renewed from {human_date(e.new_start_date)} to "
        f"{human_date(e.new_end_date)}.",
        "policy",
        e.policy_id,
    )


def claim_submitted(e: ClaimSubmitted) -> Message:
    return Message(
        e.customer_id,
        f"Claim {e.claim_number} received",
        f"We have received your claim {e.claim_number}. You can upload documents and track it "
        "in the app.",
        "claim",
        e.claim_id,
    )


def claim_status_changed(e: ClaimStatusChanged, claim_number: str | None) -> Message:
    label = f"claim {claim_number}" if claim_number else "your claim"
    body = f"{label[0].upper()}{label[1:]} {STATUS_WORDS.get(e.to_status, 'was updated')}."
    if e.to_status == "REJECTED" and e.reason:  # BR-NOT-05
        body += f" Reason: {e.reason}"
    title = (
        f"Claim {claim_number} {e.to_status.lower().replace('_', ' ')}"
        if claim_number
        else (f"Claim {e.to_status.lower().replace('_', ' ')}")
    )
    return Message(e.customer_id, title, body, "claim", e.claim_id)


def fraud_alert(e: FraudAssessed, claim_number: str | None) -> Message:
    label = claim_number or e.claim_id
    return Message(
        STAFF_QUEUE,
        f"Fraud review required: {label}",
        f"Claim {label} needs a fraud review before approval "
        f"(risk {e.risk_level}, score {e.risk_score:.2f}).",
        "claim",
        e.claim_id,
    )
