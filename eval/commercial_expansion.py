"""Offline qualification only; no predictive estimates or source acquisition."""

from datetime import datetime

from dateutil.relativedelta import relativedelta


def qualify(
    *,
    prediction_at: datetime,
    outcome_as_of: datetime,
    event_observations: list[datetime],
    horizon_months: int,
    snapshot_id: str,
    controls_available: bool,
) -> dict:
    if type(controls_available) is not bool:
        raise ValueError("controls_available must be a boolean")
    if type(horizon_months) is not int or horizon_months not in (12, 36, 60):
        raise ValueError("Supported horizons are 12, 36 and 60 months")
    dates = [prediction_at, outcome_as_of, *event_observations]
    if any(d.tzinfo is None or d.utcoffset() is None for d in dates):
        raise ValueError("Timezone-aware observation dates required")
    if not snapshot_id.strip():
        raise ValueError("A frozen snapshot identifier is required")
    eligible = sum(d <= prediction_at for d in event_observations)
    missing = []
    if not eligible:
        missing.append("known_then_events")
    if outcome_as_of < prediction_at + relativedelta(months=horizon_months):
        missing.append("mature_outcomes")
    if not controls_available:
        missing.append("qualified_controls")
    return dict(
        snapshot_id=snapshot_id,
        horizon_months=horizon_months,
        eligible_events=eligible,
        excluded_future_observations=len(event_observations) - eligible,
        status="insufficient_coverage" if missing else "eligible_for_research_review",
        missing_inputs=missing,
        predictive_validity="unvalidated",
        causal_claim=False,
    )


def main():
    """Read a local JSON qualification request; never query sources or a database."""
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    args = parser.parse_args()
    body = json.loads(args.request.read_text())
    for field in ("prediction_at", "outcome_as_of"):
        body[field] = datetime.fromisoformat(body[field])
    body["event_observations"] = [datetime.fromisoformat(d) for d in body["event_observations"]]
    print(json.dumps(qualify(**body), sort_keys=True))


if __name__ == "__main__":
    main()
