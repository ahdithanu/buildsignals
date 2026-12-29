from app.services.investigation_brief import compare_payloads, safe_url


def test_changed_updated_not_progress():
    assert compare_payloads(
        {"updated": 1, "status": "Review"}, {"updated": 2, "status": "Review"}
    ) == (["updated"], False)


def test_hidden_fields_do_not_leak():
    assert compare_payloads(
        {"private_owner_field": "secret"}, {"private_owner_field": "changed"}
    ) == ([], True)


def test_numeric_type_changes_are_preserved():
    assert compare_payloads({"updated": 1}, {"updated": 1.0}) == (["updated"], False)


def test_missing_differs_from_null():
    assert compare_payloads({}, {"status": None}) == (["status"], False)


def test_unsafe_urls_refused():
    for u in ["javascript:alert(1)", "https://user:password@example.com", "file:///tmp/a"]:
        assert safe_url(u) is None
    assert safe_url("https://example.gov/filing") == "https://example.gov/filing"


def test_anonymous_brief_refused(client):
    assert client.get("/ingestion/permits/missing/investigation-brief").status_code == 401


def test_corrupt_raw_pointer_fails_closed(db):
    import pytest
    from fastapi import HTTPException

    from app.models.ingestion import IngestionSource, PermitRecord
    from app.services.investigation_brief import build_brief
    from app.utils.org_scope import get_org_id

    org = get_org_id()
    source = IngestionSource(
        id="brief-source",
        organization_id=org,
        key="brief-local",
        name="Local source",
        adapter="csv",
        record_type="permit",
    )
    db.add(source)
    db.flush()
    db.add(
        PermitRecord(
            id="brief-permit",
            organization_id=org,
            source_id=source.id,
            external_record_id="A1",
            latest_raw_record_id="missing-raw",
            normalization_hash="0" * 64,
            status="In Review",
        )
    )
    db.commit()
    with pytest.raises(HTTPException) as error:
        build_brief(db, "brief-permit")
    assert error.value.status_code == 404
    assert not db.new and not db.dirty and not db.deleted


def test_postgres_snapshot_options_precede_queries_and_leave_auth_session(monkeypatch):
    from types import SimpleNamespace

    from sqlalchemy import event

    from app.services import investigation_brief as module

    calls = []

    class Bound:
        dialect = SimpleNamespace(name="postgresql")

        def execution_options(self, **options):
            calls.append(("options", options))
            return self

    class Snapshot:
        def __init__(self, **kw):
            assert kw["autoflush"] is False
            calls.append(("session", kw["bind"]))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            calls.append(("close", None))

        def rollback(self):
            calls.append(("rollback", None))

        def execute(self, statement):
            calls.append(("timeout", str(statement)))

    monkeypatch.setattr("sqlalchemy.orm.Session", Snapshot)
    monkeypatch.setattr(event, "listen", lambda *args: calls.append(("rls", None)))
    monkeypatch.setattr(
        module, "build_brief", lambda db, permit: calls.append(("query", permit)) or "brief"
    )
    auth = SimpleNamespace(get_bind=lambda: Bound())
    assert module.build_brief_snapshot(auth, "permit") == "brief"
    assert calls[0] == (
        "options",
        {"isolation_level": "REPEATABLE READ", "postgresql_readonly": True},
    )
    assert [x[0] for x in calls] == [
        "options",
        "session",
        "rls",
        "timeout",
        "timeout",
        "query",
        "rollback",
        "close",
    ]


def test_permit_projection_excludes_private_and_unbounded_columns():
    import pytest

    from app.services.investigation_brief import build_brief

    class Probe:
        def scalar(self, statement):
            selected = str(statement.compile()).split("FROM")[0]
            assert "substr(" in selected
            assert "owner_name" not in selected
            assert "normalization_hash" not in selected
            assert "applicant_name" not in selected
            raise RuntimeError("projection inspected")

    with pytest.raises(RuntimeError, match="projection inspected"):
        build_brief(Probe(), "permit")


def test_source_json_abstains_on_deep_nonfinite_or_nonobject():
    from app.services.investigation_brief import safe_json_payload

    for value in [
        '{"v":' + "[" * 40 + "0" + "]" * 40 + "}",
        '{"v":NaN}',
        '{"v":Infinity}',
        '{"v":1e999}',
        "[]",
        "null",
        "{broken",
    ]:
        assert safe_json_payload(value) is None


def test_source_json_depth_counter_respects_quoted_braces_and_escapes():
    import json

    from app.services.investigation_brief import safe_json_payload

    value = {"label": "[" * 50 + '\\"}' * 50, "updated": 123}
    assert safe_json_payload(json.dumps(value)) == value
