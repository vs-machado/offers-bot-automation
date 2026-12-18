from fastapi import FastAPI
from backend.app.api.v1.endpoints import (
    admin,
    magalu,
    storefront_media,
    users,
    whatsapp,
    whatsapp_management,
    whatsapp_source,
    whatsapp_website,
    whatsapp_entry,
    x_buffer,
)
from backend.app.core.db.migrations import run_migrations
from backend.app.core.credentials import credential_cipher

app = FastAPI(
    title="Offers Bot API",
    description="Backend for the Telegram Offers Bot Automation",
    version="1.0.0",
)


@app.on_event("startup")
async def validate_config_on_startup():
    """Apply Better Auth and application migrations before serving requests."""
    credential_cipher()
    await run_migrations()


@app.get("/health")
async def health_check():
    """Return liveness status after application startup completes."""
    return {"status": "healthy"}


# Include routers
app.include_router(users.router, prefix="/users", tags=["Users"])
app.include_router(magalu.router, tags=["Affiliates"])
app.include_router(admin.router, prefix="/admin", tags=["Administration"])
app.include_router(x_buffer.router, prefix="/admin", tags=["Administration"])
app.include_router(whatsapp.router)
app.include_router(whatsapp_management.router)
app.include_router(whatsapp_source.router)
app.include_router(whatsapp_website.router)
app.include_router(whatsapp_entry.router)
app.include_router(storefront_media.router)
