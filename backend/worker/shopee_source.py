"""Durable admission for the official feed before entering shared offer routing."""

from datetime import datetime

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
