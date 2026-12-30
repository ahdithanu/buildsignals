"""The small criteria payload is bounded before JSON parsing."""

import pytest

from app.middleware.property_intake_body import MAX_BUY_BOX_REQUEST_BYTES
from tests.test_property_intake_transport import exercise


@pytest.mark.parametrize("path", ["/property-buy-box", "/v1/property-buy-box/"])
def test_chunked_buy_box_body_limit_does_not_trust_declared_length(path):
    reached, sent = exercise(
        [b"x" * MAX_BUY_BOX_REQUEST_BYTES, b"y"],
        method="PUT",
        path=path,
        headers=[(b"content-length", b"1")],
    )
    assert not reached
    assert sent[0]["status"] == 413
    assert (b"cache-control", b"no-store") in sent[0]["headers"]


def test_exact_buy_box_envelope_boundary_is_replayed_without_loss():
    reached, sent = exercise(
        [b"x" * (MAX_BUY_BOX_REQUEST_BYTES - 1), b"y"], method="PUT", path="/v1/property-buy-box"
    )
    assert reached == [b"x" * (MAX_BUY_BOX_REQUEST_BYTES - 1) + b"y"]
    assert not sent


def test_declared_oversize_buy_box_body_is_refused_without_receiving():
    reached, sent = exercise(
        [],
        method="PUT",
        path="/v1/property-buy-box",
        headers=[(b"content-length", str(MAX_BUY_BOX_REQUEST_BYTES + 1).encode())],
    )
    assert not reached and sent[0]["status"] == 413
