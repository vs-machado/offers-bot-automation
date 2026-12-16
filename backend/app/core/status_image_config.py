"""Owner-bound credentials for paid Status image edits."""

import re

from backend.app.core.credentials import PREFIX, decrypt_config

CONFIG_TYPE = "status_openai_images"
DAILY_LIMIT = 10


def valid_api_key(value):
    return isinstance(value, str) and bool(
        re.fullmatch(r"sk-[A-Za-z0-9_-]{12,497}", value)
    )


def image_config(value, user_id):
    """Accept only encrypted credentials with explicit consent; fail closed."""
    if not value or not value.startswith(PREFIX):
        return {}
    try:
        config = decrypt_config(value, user_id, CONFIG_TYPE)
    except RuntimeError:
        return {}
    if (
        isinstance(config, dict)
        and config.get("accept_charges") is True
        and valid_api_key(config.get("api_key"))
    ):
        return config
    return {}
