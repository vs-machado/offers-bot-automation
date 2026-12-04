"""Durable admission for the official feed before entering shared offer routing."""

from datetime import datetime
from decimal import Decimal

from offers_bot.postgres_store import connect


def claim_observation(
    user_id: int, product_key: str, price, observed_at: datetime
) -> bool:
    """Claim a product/price for 24 hours, including across parallel workers."""
    with connect() as conn:
        return (
            conn.execute(
                """INSERT INTO shopee_source_receipts (user_id,product_key,price,observed_at)
            VALUES (%s,%s,%s,%s)
            ON CONFLICT (user_id,product_key,price) DO UPDATE SET observed_at=EXCLUDED.observed_at
            WHERE shopee_source_receipts.observed_at <= EXCLUDED.observed_at - INTERVAL '24 hours'
            RETURNING product_key""",
                (user_id, product_key, price, observed_at),
            ).fetchone()
            is not None
        )


def prune_observations() -> None:
    """Delete expired receipts as part of daily retention."""
    with connect() as conn:
        conn.execute(
            "DELETE FROM shopee_source_receipts WHERE observed_at < CURRENT_TIMESTAMP - INTERVAL '2 days'"
        )


def recent_observations(
    user_id: int, product_keys: list[str], observed_at: datetime
) -> set[tuple[str, Decimal]]:
    """Check live receipts for the current poll without reserving any products."""
    if not product_keys:
        return set()
    with connect() as conn:
        return set(
            conn.execute(
                """SELECT product_key,price FROM shopee_source_receipts
            WHERE user_id=%s AND product_key=ANY(%s)
            AND observed_at > %s - INTERVAL '24 hours'""",
                (user_id, product_keys, observed_at),
            ).fetchall()
        )
