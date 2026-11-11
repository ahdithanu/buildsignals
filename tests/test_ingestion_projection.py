import pytest

from app.services.ingestion.connectors import ConnectorResponseError
from app.services.ingestion.service import validate_source_projection


@pytest.mark.parametrize("fields", [None, [], "PROP_LOC", [None], [""]])
def test_strict_projection_rejects_invalid_allowlist(fields):
    with pytest.raises(ValueError, match="nonempty field allowlist"):
        validate_source_projection((), {"enforce_field_allowlist": True, "field_allowlist": fields})


def test_strict_projection_rejects_a_whole_page_without_echoing_payload():
    with pytest.raises(ConnectorResponseError) as error:
        validate_source_projection(
            ({"PROP_LOC": "site"}, {"PROP_LOC": "site", "ST_ADDRESS": "DO_NOT_RETAIN"}),
            {"enforce_field_allowlist": True, "field_allowlist": ["PROP_LOC"]},
        )
    assert str(error.value) == "Source response exceeds reviewed field scope"


def test_projection_is_opt_in_and_accepts_exact_allowed_rows():
    validate_source_projection(({"anything": "unchanged legacy contract"},), {})
    validate_source_projection(({"PROP_LOC": "site"},),
                               {"enforce_field_allowlist": True, "field_allowlist": ["PROP_LOC"]})
