"""Upgrade existing regional task code without activating sources or changing scope."""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scripts.configure_recurring_columbus import ACCOUNT, CLUSTER, GROUP, aws
from scripts.configure_regional_ingestion import ROLE, existing_run_task_resources, job_name
from scripts.recurring_regions import SOURCES


def schedule_update(existing, task_arn, *, run_soon=False):
    fields = ("Name", "GroupName", "ScheduleExpression", "StartDate", "EndDate",
              "ScheduleExpressionTimezone", "FlexibleTimeWindow", "State", "Target",
              "Description", "KmsKeyArn", "ActionAfterCompletion")
    spec = {k: v for k, v in existing.items() if k in fields}
    spec["Target"] = {**existing["Target"], "EcsParameters": {
        **existing["Target"]["EcsParameters"], "TaskDefinitionArn": task_arn}}
    if run_soon:
        if spec["State"] != "ENABLED" or spec["ScheduleExpression"] != "rate(1 day)":
            raise ValueError("Expedited run requires an already-enabled daily schedule")
        spec["StartDate"] = (datetime.now(timezone.utc) + timedelta(minutes=3)).isoformat()
        if spec.get("EndDate") and datetime.fromisoformat(str(spec["EndDate"]).replace("Z", "+00:00")) <= datetime.fromisoformat(spec["StartDate"]):
            raise ValueError("Expedited start must precede schedule end")
    return spec


def upgrade(*, run_soon_source=None):
    if aws("sts", "get-caller-identity")["Account"] != ACCOUNT:
        raise ValueError("Unexpected AWS account")
    code = Path(__file__).with_name("recurring_regions.py").read_text()
    baseline = aws("scheduler", "get-schedule", "--group-name", GROUP,
                   "--name", "columbus-production-daily")
    base = aws("ecs", "describe-task-definition", "--task-definition",
               baseline["Target"]["EcsParameters"]["TaskDefinitionArn"])["taskDefinition"]
    cmd = base["containerDefinitions"][0]["command"]
    org = cmd[cmd.index("--organization-id") + 1]
    plans = []
    existing_names = {s["Name"] for s in aws("scheduler", "list-schedules", "--group-name", GROUP).get("Schedules", [])}
    keys = [key for key in sorted(SOURCES) if job_name(key) in existing_names]
    if not keys or (run_soon_source and run_soon_source not in keys):
        raise ValueError("No existing regional schedules or expedited source is not scheduled")
    # Validate every target before registering or changing anything.
    for key in keys:
        schedule = aws("scheduler", "get-schedule", "--group-name", GROUP, "--name", job_name(key))
        task = aws("ecs", "describe-task-definition", "--task-definition",
                   schedule["Target"]["EcsParameters"]["TaskDefinitionArn"])["taskDefinition"]
        container = task["containerDefinitions"][0]
        command = container["command"]
        if (schedule["Target"].get("Input") or schedule["Target"]["Arn"] != CLUSTER or len(task["containerDefinitions"]) != 1
                or command[:2] != ["python", "-c"]
                or command[command.index("--source-key") + 1] != key
                or command[command.index("--organization-id") + 1] != org
                or "@sha256:" not in container["image"]):
            raise ValueError("Existing regional target identity mismatch")
        schedule_update(schedule, task["taskDefinitionArn"], run_soon=key == run_soon_source)
        plans.append((key, schedule, task))
    if run_soon_source and run_soon_source not in SOURCES:
        raise ValueError("Unknown expedited source")
    for key, schedule, task in plans:
        fields = ("family", "taskRoleArn", "executionRoleArn", "networkMode", "containerDefinitions",
                  "volumes", "placementConstraints", "requiresCompatibilities", "cpu", "memory",
                  "pidMode", "ipcMode", "proxyConfiguration", "inferenceAccelerators",
                  "ephemeralStorage", "runtimePlatform")
        spec = {k: v for k, v in task.items() if k in fields}
        container = spec["containerDefinitions"][0]
        container["command"] = [*container["command"][:2], code, *container["command"][3:]]
        arn = aws("ecs", "register-task-definition", "--cli-input-json", json.dumps(spec))["taskDefinition"]["taskDefinitionArn"]
        policy = aws("iam", "get-role-policy", "--role-name", ROLE,
                     "--policy-name", "RunVerifiedRegionalTasks")["PolicyDocument"]
        resources = sorted(set(existing_run_task_resources("RunVerifiedRegionalTasks")) | {arn})
        for statement in policy["Statement"]:
            if statement.get("Action") == "ecs:RunTask":
                statement["Resource"] = resources
        aws("iam", "put-role-policy", "--role-name", ROLE, "--policy-name",
            "RunVerifiedRegionalTasks", "--policy-document", json.dumps(policy))
        updated = schedule_update(schedule, arn, run_soon=key == run_soon_source)
        aws("scheduler", "update-schedule", "--cli-input-json", json.dumps(updated))
        print(json.dumps({"source_key": key, "task_definition": arn, "state": updated["State"],
                          "code_sha256": hashlib.sha256(code.encode()).hexdigest(),
                          "expedited": key == run_soon_source}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--confirm-production", action="store_true", required=True)
    parser.add_argument("--run-soon-source", choices=sorted(SOURCES))
    args = parser.parse_args()
    upgrade(run_soon_source=args.run_soon_source)
