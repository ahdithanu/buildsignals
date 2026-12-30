"""Private evidence writes are bounded before JSON parsing."""

import pytest

from app.middleware.property_intake_body import MAX_EVIDENCE_REQUEST_BYTES
from tests.test_property_intake_transport import exercise


@pytest.mark.parametrize(
    "path",
    [
        "/v1/property-evidence/property-id/claims",
        "/property-evidence/property-id/claims/claim-id/withdraw/",
    ],
)
def test_chunked_evidence_body_limit_counts_actual_bytes(path):
    reached, sent = exercise(
        [b"x" * MAX_EVIDENCE_REQUEST_BYTES, b"y"], path=path, headers=[(b"content-length", b"1")]
    )
    assert not reached and sent[0]["status"] == 413
    assert (b"cache-control", b"no-store") in sent[0]["headers"]


def test_evidence_envelope_boundary_is_replayed_without_loss():
    reached, sent = exercise(
        [b"x" * (MAX_EVIDENCE_REQUEST_BYTES - 1), b"y"],
        path="/v1/property-evidence/property-id/claims",
    )
    assert reached == [b"x" * (MAX_EVIDENCE_REQUEST_BYTES - 1) + b"y"]
    assert not sent


def test_evidence_declared_oversize_refuses_before_receiving_body():
    reached, sent = exercise(
        [],
        path="/v1/property-evidence/property-id/claims",
        headers=[(b"content-length", str(MAX_EVIDENCE_REQUEST_BYTES + 1).encode())],
    )
    assert not reached and sent[0]["status"] == 413
