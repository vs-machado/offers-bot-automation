"""Owner preferences for Status image generation."""

from backend.app.core.credentials import PREFIX, decrypt_config

CONFIG_TYPE = "status_codex_images"
DAILY_LIMIT = 10


def image_config(value, user_id):
    """Read explicit Codex consent; legacy API-key settings stay disabled."""
    if not value or not value.startswith(PREFIX):
        return {}
    try:
        config = decrypt_config(value, user_id, CONFIG_TYPE)
    except RuntimeError:
        return {}
    if isinstance(config, dict) and config.get("enabled") is True:
        return config
    return {}
