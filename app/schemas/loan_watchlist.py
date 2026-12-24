from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class LoanEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    type: Literal["extension", "modification", "refinance", "release", "assignment"]
    maturity_date: date | None = None
    source: str = Field(default="", max_length=2000)
    date_checked: date | None = None
    verified: bool = False
    notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def sourced_verification(self):
        if self.verified and (not self.source or not self.date_checked):
            raise ValueError("Verified history requires a source and date checked")
        if self.type == "extension" and not self.maturity_date:
            raise ValueError("An extension requires its documented maturity date")
        return self


class LoanInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    address: str = Field(min_length=1, max_length=500)
    state: str = Field(min_length=2, max_length=2)
    county: str = Field(min_length=1, max_length=100)
    parcel_id: str = Field(default="", max_length=200)
    unit_count: int | None = Field(default=None, ge=0, le=1000000)
    owner_of_record: str = Field(default="", max_length=500)
    deal_id: str | None = Field(default=None, max_length=36)
    loan_reference: str = Field(default="", max_length=200)
    lender: str = Field(min_length=1, max_length=500)
    origination_date: date | None = None
    maturity_date: date | None = None
    balance: Decimal | None = Field(default=None, ge=0, max_digits=18, decimal_places=2)
    balance_date: date | None = None
    document_number: str = Field(default="", max_length=200)
    source: str = Field(default="", max_length=2000)
    date_checked: date | None = None
    source_status: Literal["confirmed", "uncertain"] = "uncertain"
    property_match: Literal["confirmed", "uncertain"] = "uncertain"
    review_status: Literal["new", "reviewing", "reviewed"] = "new"
    documents_conflict: bool = False
    history: list[LoanEvent] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def extension_order(self):
        current = self.maturity_date
        for event in self.history:
            if (
                event.verified
                and event.maturity_date
                and event.type in {"extension", "modification"}
            ):
                if event.type == "extension" and current and event.maturity_date <= current:
                    raise ValueError(
                        "A verified extension must be later than the previous maturity"
                    )
                current = event.maturity_date
        return self


class LoanReviewUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    review_status: Literal["new", "reviewing", "reviewed"] | None = None
    source_status: Literal["confirmed", "uncertain"] | None = None
    property_match: Literal["confirmed", "uncertain"] | None = None
    documents_conflict: bool | None = None
