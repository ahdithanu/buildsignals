"""Verify the packaged Linux API and its security-sensitive native dependencies.

Run inside the production image with network disabled, using CI's synthetic
configuration. This script does not connect to a database or fetch sources.
"""
from __future__ import annotations

import importlib.metadata
import importlib.util
import json
import os
import ssl
import subprocess
import sys
from pathlib import Path

import bcrypt
import openai
import psycopg2
import uvloop
from cryptography.hazmat.backends.openssl.backend import backend
from packaging.version import Version
from psycopg2.extensions import libpq_version


def main() -> None:
    sys.path.insert(0, "/app")
    # These imports retain the complete API/agent-runtime packaging check.
    import agent_runtime  # noqa: F401
    import app.main  # noqa: F401

    assert os.getuid() == 10001
    assert all(
        importlib.util.find_spec(name) is None
        for name in ("pip", "setuptools", "wheel", "ensurepip")
    )
    importlib.metadata.distribution("psycopg2")
    assert not list(Path(psycopg2.__file__).parent.parent.glob("psycopg*_binary.libs"))
    assert Version(ssl.OPENSSL_VERSION.split()[1]) >= Version("3.5.10")
    assert backend.openssl_version_number() >= 0x40100010
    assert libpq_version() >= 180007
    for library in ("/usr/lib/libpq.so.5", "/usr/lib/libssl.so.3", "/usr/lib/libcrypto.so.3"):
        subprocess.run(["apk", "info", "--who-owns", library], check=True, capture_output=True)
    client = openai.OpenAI(api_key="synthetic-offline-constructor-check")
    client.close()  # Constructor compatibility only; no API request.
    password = b"synthetic-native-runtime-check"
    assert bcrypt.checkpw(password, bcrypt.hashpw(password, bcrypt.gensalt(rounds=4)))
    loop = uvloop.new_event_loop()
    loop.close()
    print(json.dumps({"api_import": True, "native_runtime": True, "installer_code_absent": True}))


if __name__ == "__main__":
    main()
