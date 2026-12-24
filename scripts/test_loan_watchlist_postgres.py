"""Own a disposable cached PostGIS container; migrate/test/clean it locally.

No supplied database URL is accepted. Requires Docker and the cached CI PostGIS
image. Never pulls images or connects to an existing database. Invoke with the
project virtualenv Python. Output contains no generated database credentials.
"""

import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
PORT = 62652
IMAGE = "postgis/postgis:16-3.4"


def main():
    nonce = uuid4().hex
    name = "bs-loan-watchlist-" + nonce[:12]
    password = secrets.token_hex(24)
    database = "watchlist_test_" + nonce
    created = False
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", PORT))

    def docker(*args, input=None):
        result = subprocess.run(["docker", *args], input=input, capture_output=True, timeout=120)
        if result.returncode:
            raise RuntimeError("Owned local Docker command failed: " + args[0])
        return result.stdout

    # Resolve a cached immutable digest before launch; --pull=never below.
    image = json.loads(docker("image", "inspect", IMAGE))[0]["Id"]
    try:
        with tempfile.TemporaryDirectory(prefix="bs-loan-pg-") as directory:
            envfile = Path(directory) / "postgres.env"
            envfile.write_text("POSTGRES_PASSWORD=" + password + "\n")
            envfile.chmod(0o600)
            docker(
                "run",
                "-d",
                "--pull=never",
                "--name",
                name,
                "--label",
                "buildsignals.local_nonce=" + nonce,
                "-p",
                f"127.0.0.1:{PORT}:5432",
                "--env-file",
                str(envfile),
                "--tmpfs",
                "/var/lib/postgresql/data:rw,size=512m",
                image,
            )
            created = True
            for _ in range(40):
                ready = subprocess.run(
                    ["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"],
                    capture_output=True,
                    timeout=5,
                )
                if ready.returncode == 0:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("Owned PostgreSQL did not become ready")
            docker(
                "exec",
                "-i",
                name,
                "psql",
                "-U",
                "postgres",
                "-v",
                "ON_ERROR_STOP=1",
                input=(
                    f"CREATE ROLE watchlist_restricted LOGIN NOSUPERUSER NOBYPASSRLS NOINHERIT PASSWORD '{password}';\n"
                    f"CREATE DATABASE {database};\n"
                ).encode(),
            )
            env = dict(
                os.environ,
                DATABASE_URL=f"postgresql+psycopg2://postgres:{password}@127.0.0.1:{PORT}/{database}",
                OPENROUTER_API_KEY="",
                RESEND_API_KEY="",
                SENTRY_DSN="",
                REDIS_URL="",
                ENVIRONMENT="test",
            )

            def python(*args):
                result = subprocess.run(
                    [sys.executable, *args],
                    cwd=ROOT,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                output = (result.stdout + result.stderr).replace(password, "[redacted]")
                print(output[-8000:])
                if result.returncode:
                    raise RuntimeError("Owned local qualification failed")

            python("-m", "alembic", "upgrade", "head")
            python("-m", "alembic", "check")
            docker(
                "exec",
                "-i",
                name,
                "psql",
                "-U",
                "postgres",
                "-d",
                database,
                "-v",
                "ON_ERROR_STOP=1",
                input=(
                    f"GRANT CREATE ON DATABASE {database} TO watchlist_restricted; "
                    "CREATE EXTENSION IF NOT EXISTS postgis_topology; "
                    "GRANT USAGE ON SCHEMA topology TO watchlist_restricted; "
                    "GRANT SELECT ON ALL TABLES IN SCHEMA topology TO watchlist_restricted; "
                    "GRANT USAGE ON SCHEMA public TO watchlist_restricted; "
                    "GRANT SELECT,INSERT,UPDATE,DELETE,TRUNCATE ON ALL TABLES IN SCHEMA public TO watchlist_restricted; "
                    "GRANT USAGE,SELECT ON ALL SEQUENCES IN SCHEMA public TO watchlist_restricted;"
                ).encode(),
            )
            env["TEST_POSTGRES_URL"] = (
                f"postgresql+psycopg2://watchlist_restricted:{password}@127.0.0.1:{PORT}/{database}"
            )
            env["TEST_SCHEMA_RECONCILIATION_POSTGRES_URL"] = env["TEST_POSTGRES_URL"]
            python(
                "-m",
                "pytest",
                "-q",
                "tests/test_loan_watchlist_postgres.py",
                "tests/test_rls_postgres.py",
                "tests/test_schema_reconciliation.py",
            )
            # Verify new migration reversal preserves the preceding schema.
            python("-m", "alembic", "downgrade", "20261115_0001")
            python("-m", "alembic", "upgrade", "head")
            print("PASS: fresh migrations, schema drift, restricted RLS, down/up")
    finally:
        if created:
            config = json.loads(docker("inspect", name))[0]
            if (
                config["Config"]["Labels"].get("buildsignals.local_nonce") != nonce
                or config["Image"] != image
            ):
                raise RuntimeError("Owned local cleanup identity mismatch")
            docker("rm", "-f", "-v", name)
        for attempt in range(20):
            try:
                with socket.socket() as sock:
                    sock.bind(("127.0.0.1", PORT))
                break
            except OSError:
                if attempt == 19:
                    raise
                time.sleep(0.25)
        print("Cleanup: owned container/tmpfs removed; port62652 clear")


if __name__ == "__main__":
    main()
