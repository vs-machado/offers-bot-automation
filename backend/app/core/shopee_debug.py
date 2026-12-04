"""Tenant-scoped storage for diagnostic polls; no delivery state is written."""

from psycopg.types.json import Jsonb

from backend.app.core.credentials import decrypt_config
from backend.app.core.db.sync import connect
from backend.app.core.shopee_source import CONFIG_TYPE, ShopeeDebugRun

HISTORY_LIMIT = 12


def debug_mode_enabled(conn, user_id: int) -> bool:
    """Read the saved flag for a live job that may predate the debug switch."""
    rows = conn.execute(
        "SELECT config_data FROM user_configs WHERE user_id=%s AND config_type=%s",
        (user_id, CONFIG_TYPE),
    ).fetchall()
    return any(
        decrypt_config(data, user_id, CONFIG_TYPE).get("debug_mode") is True
        for (data,) in rows
    )


def save_debug_run(user_id: int, run: ShopeeDebugRun) -> None:
    """Write one report and keep only the tenant's latest polls."""
    with connect() as conn:
        conn.execute(
            "INSERT INTO shopee_debug_runs (user_id,report) VALUES (%s,%s)",
            (user_id, Jsonb(run.model_dump(mode="json"))),
        )
        conn.execute(
            """DELETE FROM shopee_debug_runs WHERE user_id=%s AND id IN (
                SELECT id FROM shopee_debug_runs WHERE user_id=%s
                ORDER BY id DESC OFFSET %s
            )""",
            (user_id, user_id, HISTORY_LIMIT),
        )


def get_debug_runs(user_id: int) -> list[ShopeeDebugRun]:
    """Return bounded reports belonging only to the authenticated tenant."""
    with connect() as conn:
        rows = conn.execute(
            "SELECT report FROM shopee_debug_runs WHERE user_id=%s ORDER BY id DESC LIMIT %s",
            (user_id, HISTORY_LIMIT),
        ).fetchall()
    return [ShopeeDebugRun.model_validate(report) for (report,) in rows]
