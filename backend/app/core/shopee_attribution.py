"""Stable destination labels and conservative Shopee conversion aggregation."""

from decimal import Decimal, InvalidOperation
import hashlib
import re


def destination_sub_id(user_id: int, chat_id: str) -> str:
    """Return a Shopee-compatible tag without exposing the user's chat identifier."""
    fingerprint = hashlib.sha256(f"{user_id}\0{chat_id}".encode()).hexdigest()
    return f"offersbot{fingerprint[:24]}"


def summarize_conversions(nodes, destinations: dict[str, dict]) -> list[dict]:
    """Count unique completed orders; mixed-status conversion totals are unallocated."""
    totals = {}
    seen_conversions = set()
    for node in nodes:
        conversion = node.get("conversionId")
        tags = set(re.split(r"[-,|]", str(node.get("utmContent") or "")))
        matches = tags.intersection(destinations)
        if not conversion or conversion in seen_conversions or len(matches) != 1:
            continue
        seen_conversions.add(conversion)
        tag = matches.pop()
        orders, commission = totals.setdefault(tag, (set(), Decimal(0)))
        reported = node.get("orders") or []
        complete = {
            str(order["orderId"])
            for order in reported
            if order.get("orderId")
            and str(order.get("orderStatus")).upper() == "COMPLETED"
        }
        if reported and len(complete) == len(reported):
            try:
                amount = Decimal(str(node.get("totalCommission") or "0"))
                if amount.is_finite():
                    commission += amount
            except InvalidOperation:
                pass
        orders.update(complete)
        totals[tag] = orders, commission
    return [
        {
            **destination,
            "orders": len(totals[tag][0]) if tag in totals else 0,
            "commission": str(totals[tag][1]) if tag in totals else "0",
        }
        for tag, destination in destinations.items()
    ]
