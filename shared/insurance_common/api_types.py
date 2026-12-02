"""API field types shared by every service's schemas."""

from decimal import Decimal
from typing import Annotated

from pydantic import PlainSerializer

# Money leaves the API as a 2-dp string so clients never see float rounding (skill.md §6).
MoneyOut = Annotated[Decimal, PlainSerializer(lambda v: f"{v:.2f}", return_type=str)]


def money_str(value: Decimal) -> str:
    """Same format for event payloads."""
    return f"{value:.2f}"
