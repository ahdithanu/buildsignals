import re
from uuid import uuid4

import pyotp
from fastapi import APIRouter, Body, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import config
from app.config import (
    DEMO_LOGIN_EMAIL,
    DEMO_LOGIN_ENABLED,
    DEMO_LOGIN_PASSWORD,
    REFRESH_COOKIE_NAME,
    REFRESH_COOKIE_PATH,
    REFRESH_COOKIE_SAMESITE,
    REFRESH_COOKIE_SECURE,
    REFRESH_TOKEN_EXPIRE_DAYS,
)
from app.db import get_db
from app.models.ingestion import PermitRecord
from app.models.organization import Organization
from app.models.organization_membership import MemberRole, OrganizationMembership
from app.models.user import User
from app.schemas.auth import (
    DeleteAccountRequest,
    LoginRequest,
    MeResponse,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.account_lockout import lockout
from app.services.audit_service import log_change
from app.services.demo_access import DEMO_EMAIL, DEMO_MINUTES, DEMO_ORG_ID, DEMO_USER_ID
from app.services.password_policy import PasswordPolicyError, validate_password
from app.services.rate_limiter import (
    LOGIN_LIMIT,
    LOGIN_WINDOW,
    REFRESH_LIMIT,
    REFRESH_WINDOW,
    REGISTER_LIMIT,
    REGISTER_WINDOW,
    limiter,
)
from app.services.security import (
    create_access_token,
    create_refresh_token,
    decode_refresh_token,
    dummy_verify,
    hash_password,
    verify_password,
)
from app.utils.auth_deps import get_current_user, is_internal_operator
from app.utils.org_scope import RequestContext, reset_current_context, set_current_context


def _set_refresh_cookie(
    response: Response, *, user_id: str, org_id: str, token_version: int = 0,
) -> None:
    """Attach a rotated refresh JWT to the response as an httpOnly cookie."""
    refresh = create_refresh_token(
        user_id=user_id, org_id=org_id, token_version=token_version,
    )
    response.set_cookie(
        key=REFRESH_COOKIE_NAME,
        value=refresh,
        max_age=REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=REFRESH_COOKIE_SECURE,
        samesite=REFRESH_COOKIE_SAMESITE,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        key=REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
    )


def _refresh_failure(detail: str, *, clear: bool = True) -> JSONResponse:
    """401 response that also tells the browser to drop the bad cookie.

    We return a JSONResponse instead of `raise HTTPException(...)` because
    FastAPI's exception handler builds its own response and drops cookies
    attached to the route's injected `Response` object.
    """
    resp = JSONResponse(status_code=401, content={"detail": detail})
    if clear:
        _clear_refresh_cookie(resp)
    return resp

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/demo")
def demo_availability():
    return {
        "enabled": config.DEMO_ENABLED
        or (DEMO_LOGIN_ENABLED and bool(DEMO_LOGIN_EMAIL) and bool(DEMO_LOGIN_PASSWORD))
    }


@router.post("/demo", response_model=TokenResponse)
def demo_login(request: Request, response: Response, db: Session = Depends(get_db),
               payload: dict | None = Body(default=None)):
    if not config.DEMO_ENABLED:
        if not DEMO_LOGIN_ENABLED or not DEMO_LOGIN_EMAIL or not DEMO_LOGIN_PASSWORD:
            raise HTTPException(status_code=404, detail="Demo workspace is not enabled")
        return login(
            LoginRequest(email=DEMO_LOGIN_EMAIL, password=DEMO_LOGIN_PASSWORD),
            request=request,
            response=response,
            db=db,
        )
    if payload:
        raise HTTPException(status_code=422, detail="Demo login does not accept client-selected identity")
    # Use the server-resolved peer, not a client-supplied forwarding header.
    ip = request.client.host if request.client else "unknown"
    decision = limiter.check(key=f"demo:{ip}", limit=10, window_seconds=60)
    if not decision.allowed:
        return _too_many("Too many demo sessions. Try again shortly.", decision.retry_after)
    context = set_current_context(RequestContext(DEMO_ORG_ID, DEMO_USER_ID))
    try:
        user = db.get(User, DEMO_USER_ID)
        org = db.get(Organization, DEMO_ORG_ID)
        membership = db.query(OrganizationMembership).filter_by(
            organization_id=DEMO_ORG_ID, user_id=DEMO_USER_ID, role=MemberRole.viewer,
        ).first()
        if (not user or not user.is_active or not org or not org.is_active or not membership
                or user.email != DEMO_EMAIL or user.password_hash != "!nologin"
                or user.totp_enabled or user.is_superuser):
            raise HTTPException(status_code=503, detail="Demo is not prepared yet")
        if not db.query(PermitRecord.id).filter_by(organization_id=DEMO_ORG_ID, is_active=True).first():
            raise HTTPException(status_code=503, detail="Demo records are not prepared yet")
        token = create_access_token(user_id=DEMO_USER_ID, org_id=DEMO_ORG_ID,
                                    expires_minutes=DEMO_MINUTES, demo=True)
    finally:
        reset_current_context(context)
    _clear_refresh_cookie(response)
    response.headers["Cache-Control"] = "no-store"
    return TokenResponse(access_token=token, user_id=DEMO_USER_ID,
                         organization_id=DEMO_ORG_ID, role="viewer", is_demo=True)


def _client_ip(request: Request) -> str:
    """Best-effort client IP.

    `request.client.host` is the immediate peer (Render's load balancer).
    When running behind a trusted proxy, X-Forwarded-For holds the real
    client. We take the leftmost entry — note that in prod you want to
    configure uvicorn with --proxy-headers and --forwarded-allow-ips so
    `request.client.host` is already resolved correctly; this fallback
    is defensive.
    """
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",", 1)[0].strip()
    return request.client.host if request.client else "unknown"


def _too_many(detail: str, retry_after: int) -> JSONResponse:
    """429 with a Retry-After header, which well-behaved clients honor."""
    return JSONResponse(
        status_code=429,
        content={"detail": detail},
        headers={"Retry-After": str(retry_after)},
    )


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug or "org"


# ── register ────────────────────────────────────────────────────────────────

@router.post("/register", response_model=TokenResponse, status_code=201)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    # Per-IP registration throttle. Keyed on IP alone (not email) because
    # the attacker picks the emails — rate-limiting by their choice of key
    # would defeat the purpose.
    ip = _client_ip(request)
    decision = limiter.check(
        key=f"register:{ip}",
        limit=REGISTER_LIMIT,
        window_seconds=REGISTER_WINDOW,
    )
    if not decision.allowed:
        return _too_many(
            "Too many registrations from this address. Try again later.",
            decision.retry_after,
        )

    # Password policy (length ≥ 12, not digits-only, not obviously weak,
    # not containing the user's own email handle).
    try:
        validate_password(payload.password, email=payload.email)
    except PasswordPolicyError as e:
        raise HTTPException(status_code=422, detail=str(e))

    # Check email uniqueness
    if payload.email.lower() == DEMO_EMAIL:
        raise HTTPException(status_code=409, detail="Email already registered")
    existing = db.query(User).filter(User.email == payload.email).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email already registered")

    # Create user
    user = User(
        id=str(uuid4()),
        email=payload.email,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        is_active=True,
        is_superuser=False,
    )
    try:
        db.add(user)
        db.flush()

        # Public signup always creates a tenant; joining one requires an admin grant.
        org_name = (payload.organization_name or "").strip()
        if not org_name:
            owner_name = " ".join(payload.full_name.split())
            suffix = "'s workspace"
            org_name = (
                f"{owner_name[:255 - len(suffix)].rstrip()}{suffix}"
                if owner_name else "Personal workspace"
            )
        org_id = str(uuid4())
        # 63 characters + separator + UUID fit the 100-character slug column.
        # The UUID also keeps concurrent same-name signups from sharing a slug.
        slug_base = _slugify(org_name)[:63].rstrip("-")
        org = Organization(
            id=org_id,
            name=org_name,
            slug=f"{slug_base}-{org_id}",
            is_active=True,
        )
        db.add(org)
        db.flush()
        role = MemberRole.admin

        # Membership
        membership = OrganizationMembership(
            id=str(uuid4()),
            organization_id=org.id,
            user_id=user.id,
            role=role,
            is_default=True,
        )
        db.add(membership)
        db.commit()
    except IntegrityError:
        # Two concurrent registrations with the same email both pass the
        # check-then-insert above; the unique constraint on users.email lets
        # exactly one win. The loser lands here — surface the same clean 409
        # as the pre-check rather than a 500.
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered")

    log_change(
        db, "user", user.id, "register",
        actor_id=user.id, organization_id=org.id,
        new_values={"email": user.email, "role": role.value},
    )
    db.commit()

    token = create_access_token(
        user_id=user.id, org_id=org.id, token_version=user.token_version,
    )
    _set_refresh_cookie(
        response, user_id=user.id, org_id=org.id, token_version=user.token_version,
    )
    return TokenResponse(
        access_token=token,
        user_id=user.id,
        organization_id=org.id,
        role=role.value,
        is_internal_operator=is_internal_operator(user.id, role.value),
    )


# ── login ───────────────────────────────────────────────────────────────────

@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    # Two layered checks run in order:
    #   1. IP-based rate limiter (cheap, kills password-grinders fast).
    #   2. Per-account lockout (catches distributed spray across many IPs).
    # Precedence: the IP check runs first, so a single-IP grinder will see
    # a 429 well before the 423 lockout ever fires. The lockout only
    # surfaces when the attempts came from many sources.
    ip = _client_ip(request)
    email_key = payload.email.lower()
    rl_key = f"login:{email_key}:{ip}"
    decision = limiter.check(
        key=rl_key, limit=LOGIN_LIMIT, window_seconds=LOGIN_WINDOW,
    )
    if not decision.allowed:
        return _too_many(
            "Too many login attempts. Try again later.",
            decision.retry_after,
        )

    # Account-level lockout: distributed password-spray protection.
    locked, retry_after = lockout.is_locked(email_key)
    if locked:
        return JSONResponse(
            status_code=status.HTTP_423_LOCKED,
            content={"detail": "Account temporarily locked due to repeated failed logins."},
            headers={"Retry-After": str(retry_after)},
        )

    user = db.query(User).filter(User.email == payload.email).first()
    if user and user.id != DEMO_USER_ID:
        password_ok = verify_password(payload.password, user.password_hash)
    else:
        # Burn the same bcrypt CPU as a real verify so a missing email can't be
        # distinguished from a wrong password by response timing.
        dummy_verify()
        password_ok = False
    if not user or not password_ok:
        # Count this against the account, not just the IP.
        lockout.record_failure(email_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    if not user.is_active:
        raise HTTPException(status_code=401, detail="Account is inactive")

    # 2FA enforcement: if the user has confirmed 2FA enrollment, a valid
    # TOTP code is required to mint a token. Missing vs invalid get distinct
    # X-Auth-Reason headers so the frontend can render the right UI ("show
    # the TOTP prompt" vs "tell the user the code was wrong") without
    # leaking which check failed in a generic 401 message body.
    # Failures here record against the account lockout the same way a wrong
    # password would, so an attacker who guessed the password can't grind
    # codes indefinitely.
    if user.totp_enabled:
        if not payload.totp_code:
            lockout.record_failure(email_key)
            return JSONResponse(
                status_code=401,
                content={"detail": "TOTP code required"},
                headers={"X-Auth-Reason": "totp_required"},
            )
        from app.services.mfa_secrets import read_secret

        secret = read_secret(user)
        if not secret or not pyotp.TOTP(secret).verify(
            payload.totp_code, valid_window=1,
        ):
            lockout.record_failure(email_key)
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid TOTP code"},
                headers={"X-Auth-Reason": "totp_invalid"},
            )

    # Successful login — clear both the IP bucket and the account
    # lockout counter so a user who mistyped twice doesn't carry the
    # failed attempts forward into their next session.
    limiter.reset(rl_key)
    lockout.reset(email_key)

    # Pick the default active workspace, or the earliest active membership.
    membership = (
        db.query(OrganizationMembership)
        .join(Organization, Organization.id == OrganizationMembership.organization_id)
        .filter(
            OrganizationMembership.user_id == user.id,
            Organization.is_active.is_(True),
        )
        .order_by(OrganizationMembership.is_default.desc(), OrganizationMembership.joined_at.asc(),
                  OrganizationMembership.id.asc())
        .first()
    )
    if not membership:
        raise HTTPException(status_code=403, detail="User has no active organization membership")

    token = create_access_token(
        user_id=user.id, org_id=membership.organization_id,
        token_version=user.token_version,
    )
    _set_refresh_cookie(
        response, user_id=user.id, org_id=membership.organization_id,
        token_version=user.token_version,
    )
    return TokenResponse(
        access_token=token,
        user_id=user.id,
        organization_id=membership.organization_id,
        role=membership.role.value,
        is_internal_operator=is_internal_operator(user.id, membership.role.value),
    )


# ── refresh ─────────────────────────────────────────────────────────────────

@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    refresh_cookie: str | None = Cookie(default=None, alias=REFRESH_COOKIE_NAME),
):
    """Exchange a valid refresh cookie for a new access token.

    Rotates the refresh cookie on every call: the old refresh token is
    replaced with a fresh one carrying a new `exp`, so a stolen cookie
    has a bounded useful lifetime even without a server-side blocklist.
    Public route (see PUBLIC_PATH_PREFIXES); authentication is via the
    cookie, not an Authorization header.
    """
    ip = _client_ip(request)
    decision = limiter.check(
        key=f"refresh:{ip}",
        limit=REFRESH_LIMIT,
        window_seconds=REFRESH_WINDOW,
    )
    if not decision.allowed:
        return _too_many(
            "Too many refresh attempts. Try again later.",
            decision.retry_after,
        )

    if not refresh_cookie:
        # No cookie to clear — just 401.
        return _refresh_failure("Missing refresh cookie", clear=False)
    claims = decode_refresh_token(refresh_cookie)
    if not claims:
        return _refresh_failure("Invalid or expired refresh token")

    user_id = claims.get("sub")
    org_id = claims.get("org_id")
    if not user_id or not org_id or user_id == DEMO_USER_ID or org_id == DEMO_ORG_ID:
        return _refresh_failure("Malformed refresh token")

    user = db.get(User, user_id)
    if not user or not user.is_active:
        return _refresh_failure("User no longer active")

    # Token-version revocation check: /auth/logout-all bumps user.token_version,
    # which invalidates every refresh cookie minted before that bump. A claim
    # missing `tv` is treated as version 0 (legacy tokens minted pre-feature).
    cookie_tv = claims.get("tv", 0)
    if cookie_tv != user.token_version:
        return _refresh_failure("Refresh token revoked")

    membership = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.organization_id == org_id,
        )
        .first()
    )
    if not membership:
        return _refresh_failure("Membership revoked")

    organization = db.get(Organization, org_id)
    if not organization or not organization.is_active:
        return _refresh_failure("Organization no longer active")

    access = create_access_token(
        user_id=user_id, org_id=org_id, token_version=user.token_version,
    )
    _set_refresh_cookie(
        response, user_id=user_id, org_id=org_id, token_version=user.token_version,
    )
    return TokenResponse(
        access_token=access,
        user_id=user_id,
        organization_id=org_id,
        role=membership.role.value,
        is_internal_operator=is_internal_operator(user_id, membership.role.value),
    )


# ── logout ──────────────────────────────────────────────────────────────────

@router.post("/logout", status_code=204)
def logout(response: Response):
    """Clear the refresh cookie. Idempotent; safe to call without a session."""
    _clear_refresh_cookie(response)
    # Returning None lets FastAPI use the injected `response` (with the
    # Set-Cookie clearing header) rather than constructing a new 204.
    return None


# ── logout-all ─────────────────────────────────────────────────────────────

@router.post("/logout-all", status_code=204)
def logout_all(
    response: Response,
    db: Session = Depends(get_db),
    principal: dict = Depends(get_current_user),
):
    """Revoke every outstanding refresh token for the current user.

    Bumps `user.token_version`. The next /auth/refresh that arrives with a
    cookie carrying the old version compares `claims['tv'] != user.token_version`
    and is rejected with 401. The immediate access token the caller is holding
    stays valid for the remainder of its 15-minute TTL — that's an accepted
    tradeoff to avoid a per-request DB lookup on every authenticated call.
    """
    user: User = principal["user"]
    user.token_version = (user.token_version or 0) + 1
    db.add(user)
    db.commit()
    log_change(
        db, "user", user.id, "logout_all",
        actor_id=user.id, organization_id=principal["org_id"],
        new_values={"token_version": user.token_version},
    )
    db.commit()
    _clear_refresh_cookie(response)
    return None


# ── me ──────────────────────────────────────────────────────────────────────

@router.get("/me", response_model=MeResponse)
def me(principal: dict = Depends(get_current_user)):
    return MeResponse(
        is_demo=principal.get("is_demo", False),
        user=UserResponse.model_validate(principal["user"]),
        organization_id=principal["org_id"],
        role=principal["role"],
        is_internal_operator=is_internal_operator(
            principal["user_id"], principal["role"], is_demo=principal.get("is_demo", False),
        ),
    )


# ── delete account (GDPR self-service erasure) ──────────────────────────────

@router.post("/delete-account", status_code=204)
def delete_account(
    payload: DeleteAccountRequest,
    response: Response,
    db: Session = Depends(get_db),
    principal: dict = Depends(get_current_user),
):
    """Permanently delete the caller's own account (GDPR right to erasure).

    Requires re-entering the current password. Irreversible.

    The user row holds the personal data (email, name, password hash, 2FA
    secret); deleting it is the erasure. FKs handle the rest: memberships and
    password-reset tokens cascade away, and authored records (deals, audit
    rows, buy boxes) have their `created_by`/`actor_id` set NULL — the org's
    data stays, the personal link is severed.

    Guard: a user who is the SOLE admin of an org can't self-delete — that
    would orphan the org with no one able to manage it. They must promote
    another admin (or delete the org) first.
    """
    user: User = principal["user"]

    if not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=403, detail="Password is incorrect")

    # Block if the user is the only admin of any org they belong to.
    admin_memberships = (
        db.query(OrganizationMembership)
        .filter(
            OrganizationMembership.user_id == user.id,
            OrganizationMembership.role == MemberRole.admin,
        )
        .all()
    )
    sole_admin_orgs: list[str] = []
    for m in admin_memberships:
        other_admins = (
            db.query(OrganizationMembership)
            .filter(
                OrganizationMembership.organization_id == m.organization_id,
                OrganizationMembership.role == MemberRole.admin,
                OrganizationMembership.user_id != user.id,
            )
            .count()
        )
        if other_admins == 0:
            org = db.get(Organization, m.organization_id)
            sole_admin_orgs.append(org.name if org else m.organization_id)
    if sole_admin_orgs:
        raise HTTPException(
            status_code=409,
            detail=(
                "You are the only admin of: "
                + ", ".join(sole_admin_orgs)
                + ". Promote another admin or delete the organization first."
            ),
        )

    user_id = user.id
    # Audit before delete. The row's actor_id FK is SET NULL when the user
    # row goes, so the trail keeps entity_id + action, not a dangling pointer.
    log_change(
        db, "user", user_id, "account_deleted",
        actor_id=user_id, organization_id=principal["org_id"],
    )
    db.commit()

    db.delete(user)
    db.commit()

    _clear_refresh_cookie(response)
    return None
