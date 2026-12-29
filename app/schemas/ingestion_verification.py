"""Strict, bounded-input contract for offline record reconciliation (not source attestation)."""

from datetime import datetime
from ipaddress import ip_address
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    field_validator,
    model_validator,
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class VerificationManifest(StrictModel):
    source_key: str = Field(min_length=1, max_length=255)
    org_id: str = Field(min_length=1, max_length=255)
    record_type: Literal["permit", "parcel", "planning"]
    source_url: str = Field(min_length=1, max_length=2000)
    scope: str = Field(min_length=1, max_length=2000)
    captured_at: datetime
    source_count_before: StrictInt | None = Field(default=None, ge=0)
    source_count_after: StrictInt | None = Field(default=None, ge=0)
    pagination_complete: StrictBool

    @field_validator("captured_at", mode="before")
    @classmethod
    def aware_timestamp(cls, value):
        if type(value) is not str:
            raise ValueError("ISO timestamp required")
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("Timezone required")
        return parsed

    @field_validator("source_url")
    @classmethod
    def safe_url(cls, value):
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"https", "http"}
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.fragment
            or any(ord(char) < 33 for char in value)
        ):
            raise ValueError("Public source URL required")
        host = parsed.hostname.lower().rstrip(".")
        if host == "localhost" or host.endswith((".localhost", ".local")) or "." not in host:
            raise ValueError("Public source hostname required")
        try:
            address = ip_address(host)
        except ValueError:
            address = None
        if (address is not None and not address.is_global) or (
            address is None and all(char in "0123456789." for char in host)
        ):
            raise ValueError("Public source address required")
        try:
            parsed.port
        except ValueError:
            raise ValueError("Invalid port") from None
        return value


class MappingRule(StrictModel):
    source_field: str = Field(min_length=1, max_length=255)
    canonical_field: str = Field(min_length=1, max_length=255)
    value_semantics: Literal["unknown", "business_dba", "legal_entity", "person"] = "unknown"
    transform: str | None = Field(default=None, max_length=100)
    transform_options: dict[str, Any] | None = None
    default_value: dict[str, Any] | None = None
    is_required: StrictBool = False
    is_active: StrictBool = True


class SourceRecord(StrictModel):
    locator: str = Field(min_length=1, max_length=1000)
    payload: dict[str, Any]
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class OutputRecord(StrictModel):
    source_locator: str = Field(min_length=1, max_length=1000)
    external_record_id: str = Field(min_length=1, max_length=1000)
    source_content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    values: dict[str, Any]


class VerificationBatch(StrictModel):
    schema_version: StrictInt
    manifest: VerificationManifest
    field_mappings: dict[str, str] = Field(default_factory=dict)
    mapping_rules: list[MappingRule] = Field(default_factory=list, max_length=256)
    defaults: dict[str, Any] = Field(default_factory=dict)
    required_fields: list[str] = Field(default_factory=list, max_length=256)
    # Rows are validated individually so malformed records receive bounded reason codes.
    source_records: list[Any] = Field(max_length=10000)
    output_records: list[Any] = Field(max_length=10000)

    @model_validator(mode="after")
    def unambiguous(self):
        if self.schema_version != 1 or (self.mapping_rules and self.field_mappings):
            raise ValueError("Unsupported or ambiguous contract")
        if len(set(self.required_fields)) != len(self.required_fields):
            raise ValueError("Duplicate required fields")
        return self
