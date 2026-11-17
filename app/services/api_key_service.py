from __future__ import annotations

import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import bind_session_org
from app.models.api_key import OrganizationApiKey
from app.schemas.organization import ApiKeyResponse
from app.services.rate_limiter import PUBLIC_API_KEY_LIMIT, PUBLIC_API_KEY_WINDOW

KEY_PREFIX = "bs_live"
DEFAULT_EXPIRATION_DAYS = 90
ROTATION_WARNING_DAYS = 14


def hash_api_key(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def generate_api_key() -> str:
    return f"{KEY_PREFIX}_{secrets.token_urlsafe(32)}"


def _public_key_prefix(secret: str) -> str:
    parts = secret.split("_", 2)
    if len(parts) == 3:
        return f"{parts[0]}_{parts[1]}_{parts[2][:8]}"
    return secret[:18]


def serialize_scopes(scopes: list[str]) -> str:
    return json.dumps(sorted(set(scopes)))


def parse_scopes(raw: str) -> list[str]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError:
        return []
    if not isinstance(value, list):
        return []
    return sorted(str(scope) for scope in value)


def to_response(
    api_key: OrganizationApiKey,
    *,
    usage_total_calls: int = 0,
    usage_last_called_at: datetime | None = None,
    now: datetime | None = None,
) -> ApiKeyResponse:
    now = now or datetime.now(timezone.utc)
    expires_at = api_key.expires_at
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return ApiKeyResponse(
        id=api_key.id,
        name=api_key.name,
        key_prefix=api_key.key_prefix,
        scopes=parse_scopes(api_key.scopes),
        created_by=api_key.created_by,
        created_at=api_key.created_at,
        revoked_at=api_key.revoked_at,
        revoked_by=api_key.revoked_by,
        last_used_at=api_key.last_used_at,
        expires_at=api_key.expires_at,
        rotation_due=bool(expires_at and expires_at <= now + timedelta(days=ROTATION_WARNING_DAYS)),
        usage_total_calls=usage_total_calls,
        usage_last_called_at=usage_last_called_at,
        rate_limit_limit=PUBLIC_API_KEY_LIMIT,
        rate_limit_window_seconds=PUBLIC_API_KEY_WINDOW,
    )


def create_api_key(
    db: Session,
    *,
    organization_id: str,
    name: str,
    scopes: list[str],
    actor_id: str,
    expires_at: datetime | None = None,
) -> tuple[OrganizationApiKey, str]:
    secret = generate_api_key()
    expires_at = expires_at or datetime.now(timezone.utc) + timedelta(days=DEFAULT_EXPIRATION_DAYS)
    api_key = OrganizationApiKey(
        organization_id=organization_id,
        name=name.strip(),
        key_hash=hash_api_key(secret),
        key_prefix=_public_key_prefix(secret),
        scopes=serialize_scopes(scopes),
        created_by=actor_id,
        expires_at=expires_at,
    )
    db.add(api_key)
    return api_key, secret


def revoke_api_key(db: Session, *, api_key: OrganizationApiKey, actor_id: str) -> OrganizationApiKey:
    if api_key.revoked_at is None:
        api_key.revoked_at = datetime.now(timezone.utc)
        api_key.revoked_by = actor_id
        db.add(api_key)
    return api_key


def authenticate_api_key(db: Session, *, secret: str) -> OrganizationApiKey | None:
    now = datetime.now(timezone.utc)
    key_hash = hash_api_key(secret)
    if db.get_bind().dialect.name == "postgresql":
        # No tenant is known yet. The api_key_hash_lookup policy exposes only
        # the row matching this transaction-local hash (migration 20260928_0009).
        db.execute(text("SELECT set_config('app.api_key_hash', :hash, true)"), {"hash": key_hash})
    api_key = db.query(OrganizationApiKey).filter(
        OrganizationApiKey.key_hash == key_hash,
        OrganizationApiKey.revoked_at.is_(None),
    ).first()
    if api_key is None:
        return None
    expires_at = api_key.expires_at
    if expires_at and expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at and expires_at <= now:
        return None
    # The key is valid: everything else in this request, starting with the
    # last_used_at update below, runs as the key's organization.
    bind_session_org(db, api_key.organization_id)
    api_key.last_used_at = now
    db.add(api_key)
    db.commit()
    db.refresh(api_key)
    return api_key


def has_scope(api_key: OrganizationApiKey, required_scope: str) -> bool:
    scopes = set(parse_scopes(api_key.scopes))
    if "admin" in scopes:
        return True
    if required_scope == "read" and "write" in scopes:
        return True
    return required_scope in scopes
