"""User-owned settings for one automatic Status feed."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, model_validator

from backend.app.core.offer_categories import OfferCategory

Phone = Annotated[str, Field(pattern=r"^[1-9][0-9]{7,14}$")]
STATUS_CHAT = "status@broadcast"


class StatusSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    connection_id: int | None = Field(default=None, gt=0)
    enabled: StrictBool = False
    daily_limit: int = Field(default=2, ge=2, le=10, strict=True)
    categories: list[OfferCategory] | None = None
    coupon_only: StrictBool = False
    contacts: list[Phone] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def validate_audience(self):
        if len(set(self.contacts)) != len(self.contacts):
            raise ValueError("Remova números repetidos da audiência do Status.")
        if self.enabled and (self.connection_id is None or not self.contacts):
            raise ValueError(
                "Selecione uma conta e informe contatos que aceitaram receber ofertas."
            )
        return self
