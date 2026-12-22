"""Own a disposable browser-test database; never accept an external target."""

import json
import os
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def main():
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    with TemporaryDirectory(prefix="buildsignals-investigation-") as directory:
        os.environ.update(
            DATABASE_URL=f"sqlite:///{directory}/brief.db",
            SECRET_KEY=secrets.token_urlsafe(48),
            ENVIRONMENT="development",
            ALLOW_ANONYMOUS="false",
            REFRESH_COOKIE_SECURE="false",
            REFRESH_COOKIE_SAMESITE="lax",
            REFRESH_COOKIE_NAME="bs_local_brief",
            CORS_ALLOWED_ORIGINS="http://127.0.0.1:8190",
            GLOBAL_RATE_LIMIT="100000",
            LOGIN_RATE_LIMIT="100000",
            REFRESH_RATE_LIMIT="100000",
            DEMO_ENABLED="false",
            REDIS_URL="",
            RESEND_API_KEY="",
            SENTRY_DSN="",
            OPENROUTER_API_KEY="",
            OPENAI_API_KEY="",
            ANTHROPIC_API_KEY="",
            SCORING_MODE="deterministic",
        )
        import uvicorn
        from alembic.config import Config

        from alembic import command

        config = Config(str(root / "alembic.ini"))
        config.set_main_option("script_location", str(root / "alembic"))
        command.upgrade(config, "head")
        from app.db import SessionLocal, engine
        from app.main import app
        from tests.investigation_brief_fixtures import seed_brief

        with SessionLocal() as db:
            fixture = seed_brief(db)
            other = seed_brief(db)
            db.commit()
        receipt = root / "data/qualification/investigation-brief-local/browser-fixture.json"
        receipt.parent.mkdir(parents=True, exist_ok=True)
        receipt.parent.chmod(0o700)
        receipt.write_text(
            json.dumps(
                {**fixture, "foreign_permit_id": other["permit_id"], "synthetic_fixture": True}
            )
        )
        receipt.chmod(0o600)
        try:
            uvicorn.run(app, host="127.0.0.1", port=8189, log_level="warning")
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
