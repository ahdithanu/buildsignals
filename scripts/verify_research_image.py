"""Offline checks for Dockerfile.research, using only packaged synthetic fixtures.

Run with both Python and Python -O. These are packaging/compatibility checks,
not source qualification, predictive validation, or production acceptance.
"""
from __future__ import annotations

import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
import re
import ssl
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import cryptography.hazmat.bindings.openssl.binding as openssl  # noqa: E402
import psycopg2  # noqa: E402
import sqlalchemy  # noqa: E402
from cryptography.fernet import Fernet  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app.services import mfa_secrets  # noqa: E402
from eval.replay import dv_outcomes, outcome_contract  # noqa: E402
from eval.replay.driver import CutoffSignal  # noqa: E402
from eval.replay.evaluate import (  # noqa: E402
    conventional_false_positive_rate,
    false_discovery_rate,
    false_positive_rate,
    load_protocol,
)

FIXTURES = ROOT / "eval/replay/fixtures"
T = datetime(2026, 6, 2, tzinfo=timezone.utc)


def normalize(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def openssl_release(text):
    match = re.match(r"OpenSSL (\d+)\.(\d+)\.(\d+)(?:\s|$)", text)
    if match is None:
        raise ValueError("Unsupported OpenSSL version text")
    return tuple(map(int, match.groups()))


def deny_external_io(event, args):
    if event in {"socket.connect", "socket.bind", "socket.getaddrinfo", "subprocess.Popen", "os.system", "os.posix_spawn"}:
        raise RuntimeError("External I/O forbidden in research verification")
    if event == "sqlite3.connect" and args[0] != ":memory:":
        raise RuntimeError("Only in-memory synthetic SQLite is permitted")


class ResearchImageChecks(unittest.TestCase):
    def test_identity_and_exact_runtime(self):
        self.assertEqual(os.getuid(), 10001)
        pins = {}
        for line in (ROOT / "requirements-research-constraints.txt").read_text().splitlines():
            if line.strip() and not line.lstrip().startswith("#"):
                name, version = line.strip().split("==")
                self.assertNotIn(normalize(name), pins)
                pins[normalize(name)] = version
        installed = list(metadata.distributions())
        actual = {normalize(dist.metadata["Name"]): dist.version for dist in installed}
        self.assertEqual(len(actual), len(installed), "Duplicate distribution metadata")
        self.assertEqual(actual, pins)
        for name in ("pip", "setuptools", "wheel", "ensurepip"):
            self.assertIsNone(importlib.util.find_spec(name), name)

    def test_native_runtime(self):
        self.assertGreaterEqual(openssl_release(ssl.OPENSSL_VERSION), (3, 5, 10))
        binding = openssl.Binding()
        self.assertGreaterEqual(openssl_release(binding.ffi.string(binding.lib.OpenSSL_version(0)).decode("ascii")), (4, 1, 1))
        self.assertGreaterEqual(psycopg2.extensions.libpq_version(), 180007)
        self.assertEqual(sqlalchemy.__version__, "2.1.2")

    def test_version_floor_controls(self):
        self.assertEqual(openssl_release("OpenSSL 3.5.10 12 Nov 2026"), (3, 5, 10))
        self.assertLess(openssl_release("OpenSSL 3.5.9 1 Jan 2026"), (3, 5, 10))
        self.assertLess(openssl_release("OpenSSL 4.1.0 1 Jan 2026"), (4, 1, 1))
        self.assertGreaterEqual(openssl_release("OpenSSL 4.1.1 1 Jan 2026"), (4, 1, 1))
        with self.assertRaises(ValueError):
            openssl_release("LibreSSL 9.0.0")

    def test_protocol_and_original_bytes(self):
        old = FIXTURES / "dv_v0_evaluation_protocol.json"
        original = load_protocol(old)
        current = load_protocol(FIXTURES / "dv_v0_evaluation_protocol_v2.json")
        self.assertEqual(outcome_contract.contract_version(original), outcome_contract.LEGACY_VERSION)
        self.assertEqual(outcome_contract.contract_version(current), outcome_contract.V2_VERSION)
        self.assertEqual(current["original_protocol_sha256"], hashlib.sha256(old.read_bytes()).hexdigest())
        self.assertEqual(current["status"], "versioned_clarification_not_original_predeclaration")
        self.assertNotIn("predeclared_on", current)
        current["false_discovery_tolerance"] = .1
        with self.assertRaises(ValueError):
            outcome_contract.contract_version(current)

    def test_exact_window_boundaries(self):
        bounds = outcome_contract.v2_window_bounds
        params = dict(period_days=30, horizon_windows=3, reporting_lag_days=7)
        windows, knowledge = bounds(T, **params)
        self.assertEqual(windows, [(T + timedelta(days=k * 30), T + timedelta(days=(k + 1) * 30)) for k in range(3)])
        self.assertEqual(knowledge, T + timedelta(days=97))
        for invalid in (T.replace(tzinfo=None), T + timedelta(microseconds=1)):
            with self.assertRaises(ValueError):
                bounds(invalid, **params)
        with self.assertRaises(ValueError):
            bounds(T, **{**params, "period_days": True})

    def test_missing_outcome_is_not_zero_and_metric_alias_is_preserved(self):
        signals = [CutoffSignal(as_of=T + timedelta(days=i), status="fired" if i < 2 else "no_signal", value=1,
                                drivers=[], fingerprint="synthetic", mode="known_then") for i in range(5)]
        outcomes = {signals[0].as_of: 1, signals[1].as_of: 0, signals[2].as_of: 0, signals[3].as_of: 0}
        protocol = {"outcome_threshold": 1, "false_positive_tolerance": .33}
        legacy = false_positive_rate(signals, outcomes=outcomes, protocol=protocol)
        canonical = false_discovery_rate(signals, outcomes=outcomes, protocol=protocol)
        conventional = conventional_false_positive_rate(signals, outcomes=outcomes, protocol=protocol)
        self.assertEqual(legacy["false_positive_rate"], canonical["false_discovery_rate"])
        self.assertEqual((canonical["numerator"], canonical["denominator"]), (1, 2))
        self.assertEqual((conventional["numerator"], conventional["denominator"]), (1, 3))
        missing = false_discovery_rate(signals[:1], outcomes={}, protocol=protocol)
        zero = false_discovery_rate(signals[:1], outcomes={T: 0}, protocol=protocol)
        self.assertEqual(missing["denominator"], 0)
        self.assertEqual(zero["denominator"], 1)
        self.assertEqual(zero["false_discovery_rate"], 1)
        self.assertEqual(dv_outcomes.OUTCOME_NEGATIVE, 0)

    def test_mfa_crypto_compatibility(self):
        names = ("MFA_ENCRYPTION_KEYS", "MFA_ACTIVE_KEY_ID")
        previous = {name: os.environ.get(name) for name in names}
        try:
            os.environ.update(MFA_ENCRYPTION_KEYS=json.dumps({"synthetic": Fernet.generate_key().decode()}), MFA_ACTIVE_KEY_ID="synthetic")
            encrypted = mfa_secrets.encrypt_secret("synthetic-user", "JBSWY3DPEHPK3PXP")
            self.assertEqual(mfa_secrets.decrypt_secret("synthetic-user", encrypted), "JBSWY3DPEHPK3PXP")
            with self.assertRaises(HTTPException):
                mfa_secrets.decrypt_secret("different-user", encrypted)
            with self.assertRaises(HTTPException):
                mfa_secrets.decrypt_secret("synthetic-user", encrypted[:-3] + "bad")
        finally:
            for name, value in previous.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value

    def test_application_import_origins(self):
        for name, module in tuple(sys.modules.items()):
            if name == "app" or name.startswith(("app.", "eval.replay")):
                origin = getattr(module, "__file__", None)
                self.assertIsNotNone(origin, name)
                self.assertTrue(Path(origin).resolve().is_relative_to(ROOT), name)


if __name__ == "__main__":
    sys.addaudithook(deny_external_io)
    unittest.main()
