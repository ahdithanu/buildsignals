"""Let API key authentication find the presented key under row-level security.

`organization_api_keys` is tenant-isolated, but an API key request has no tenant
until the key has been looked up, so the lookup matched no rows and every
public API call was rejected. This adds a SELECT-only policy that exposes
exactly the row whose hash equals the transaction-local `app.api_key_hash`
setting, which the application sets to the SHA-256 of the presented secret.

The setting is NULL unless the application sets it, so the policy admits no
rows by default. It grants no INSERT, UPDATE or DELETE; those still require
the tenant policy.
"""

from alembic import op

revision = "20260928_0009"
down_revision = "20260928_0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute(
        'CREATE POLICY api_key_hash_lookup ON "organization_api_keys" '
        "FOR SELECT "
        "USING (key_hash = current_setting('app.api_key_hash', true))"
    )


def downgrade() -> None:
    if op.get_bind().dialect.name != "postgresql":
        return
    op.execute('DROP POLICY IF EXISTS api_key_hash_lookup ON "organization_api_keys"')
