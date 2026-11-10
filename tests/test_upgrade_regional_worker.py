from copy import deepcopy

import pytest

from scripts import upgrade_regional_worker as upgrader
from scripts.upgrade_regional_worker import schedule_update


def test_worker_upgrade_preserves_scope_and_disabled_state():
    original = {"Name": "region-example", "GroupName": "buildsignals-ingestion",
                "State": "DISABLED", "ScheduleExpression": "rate(1 day)",
                "StartDate": "2026-01-01T00:00:00Z", "CreationDate": "ignored",
                "FlexibleTimeWindow": {"Mode": "OFF"},
                "Target": {"Arn": "cluster", "RoleArn": "role", "RetryPolicy": {"MaximumRetryAttempts": 2},
                           "EcsParameters": {"TaskDefinitionArn": "old", "TaskCount": 1}}}
    snapshot = deepcopy(original)
    updated = schedule_update(original, "new")
    assert original == snapshot
    assert updated["State"] == "DISABLED"
    assert updated["StartDate"] == original["StartDate"]
    assert updated["Target"]["RoleArn"] == "role"
    assert updated["Target"]["RetryPolicy"] == original["Target"]["RetryPolicy"]
    assert updated["Target"]["EcsParameters"]["TaskDefinitionArn"] == "new"
    assert "CreationDate" not in updated
    with pytest.raises(ValueError, match="already-enabled"):
        schedule_update(original, "new", run_soon=True)
    original["State"] = "ENABLED"
    original["EndDate"] = "2026-01-01T00:00:00Z"
    with pytest.raises(ValueError, match="schedule end"):
        schedule_update(original, "new", run_soon=True)


@pytest.mark.parametrize("hazard", ["override", "disabled"])
def test_upgrade_rejects_unsafe_targets_before_any_cloud_write(monkeypatch, hazard):
    key = "seattle_wa_land_use_permits"
    writes = []

    def aws(service, action, *args):
        if action == "get-caller-identity":
            return {"Account": upgrader.ACCOUNT}
        if action == "list-schedules":
            return {"Schedules": [{"Name": upgrader.job_name(key)}]}
        if action == "get-schedule":
            baseline = "columbus-production-daily" in args
            target = {"Arn": upgrader.CLUSTER, "EcsParameters": {"TaskDefinitionArn": "baseline" if baseline else "regional"}}
            if not baseline and hazard == "override":
                target["Input"] = '{"containerOverrides":[]}'
            return {"Name": "example", "GroupName": upgrader.GROUP,
                    "State": "DISABLED" if hazard == "disabled" else "ENABLED",
                    "ScheduleExpression": "rate(1 day)", "Target": target}
        if action == "describe-task-definition":
            return {"taskDefinition": {"taskDefinitionArn": "regional", "containerDefinitions": [
                {"image": "example@sha256:abc", "command": ["python", "-c", "old",
                    "--organization-id", "production-org", "--source-key", key]}]}}
        writes.append((service, action))
        pytest.fail("No mutation expected")

    monkeypatch.setattr(upgrader, "aws", aws)
    monkeypatch.setattr(upgrader, "SOURCES", {key: ("applieddate", "application")})
    with pytest.raises(ValueError):
        upgrader.upgrade(run_soon_source=key)
    assert not writes
