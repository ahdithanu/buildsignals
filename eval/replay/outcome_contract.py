"""Version dispatch for observed-activity outcomes; no validation or data acquisition."""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Mapping

LEGACY_VERSION = "legacy-implementation-v1"
V2_VERSION = "sustained-activity-v2"
V2_CONTRACT = {
    "version": V2_VERSION, "period_days": 30, "horizon_windows": 3,
    "cutoff_anchor": "utc_midnight_required", "first_window_offset": 0,
    "window_closure": "left_closed_right_open",
    "evaluation_as_of": "T + H*P + reporting_lag_days",
    "source_scope": "exactly_one_pinned_source", "legacy_result_compatible": False,
}


def contract_version(protocol: Mapping) -> str:
    """No explicit contract means legacy reproduction, not protocol correction."""
    if "outcome_contract" not in protocol:
        return LEGACY_VERSION
    contract = protocol["outcome_contract"]
    if type(contract) is not dict or contract != V2_CONTRACT:
        raise ValueError("Unsupported or changed outcome contract")
    if (type(contract["period_days"]) is not int or
            type(contract["horizon_windows"]) is not int or
            type(contract["first_window_offset"]) is not int or
            contract["legacy_result_compatible"] is not False):
        raise ValueError("Invalid outcome contract types")
    definition = protocol.get("outcome_definition", {}).get("value", {})
    if (type(definition.get("window_days")) is not int or definition["window_days"] != 30 or
            type(definition.get("horizon_windows_H")) is not int or definition["horizon_windows_H"] != 3):
        raise ValueError("Outcome definition differs from contract")
    if (definition.get("outcome_window") != "Defined exclusively by outcome_contract; no independent window rule." or
            definition.get("evaluation_cutoff_T_eval") != "Defined exclusively by outcome_contract.evaluation_as_of."):
        raise ValueError("Duplicate outcome timing rules are not permitted in v2")
    horizon = protocol.get("horizon_days")
    horizon = horizon.get("value") if isinstance(horizon, Mapping) else horizon
    if type(horizon) is not int or horizon != 90:
        raise ValueError("Protocol horizon differs from v2 windows")
    legacy = protocol.get("false_positive_tolerance")
    legacy = legacy.get("value") if isinstance(legacy, Mapping) else legacy
    canonical = protocol.get("false_discovery_tolerance")
    if (type(legacy) not in (int, float) or not math.isfinite(legacy) or
            type(canonical) not in (int, float) or not math.isfinite(canonical)
            or not 0 <= canonical <= 1 or canonical != legacy):
        raise ValueError("Legacy and canonical tolerance semantics differ")
    return V2_VERSION


def v2_window_bounds(cutoff: datetime, *, period_days: int, horizon_windows: int,
                     reporting_lag_days: int) -> tuple[list[tuple[datetime, datetime]], datetime]:
    """Exact UTC-midnight half-open windows and the later knowledge cutoff."""
    if (type(period_days) is not int or period_days != 30 or
            type(horizon_windows) is not int or horizon_windows != 3 or
            type(reporting_lag_days) is not int or not 0 <= reporting_lag_days <= 60):
        raise ValueError("V2 requires P=30, H=3 and integer lag 0..60")
    if not isinstance(cutoff, datetime) or cutoff.tzinfo is None:
        raise ValueError("V2 requires an aware UTC-midnight cutoff")
    cutoff = cutoff.astimezone(timezone.utc)
    if cutoff.time().isoformat() != "00:00:00":
        raise ValueError("V2 requires a UTC-midnight cutoff; no implicit flooring")
    span = timedelta(days=period_days)
    windows = [(cutoff + k * span, cutoff + (k + 1) * span) for k in range(horizon_windows)]
    return windows, windows[-1][1] + timedelta(days=reporting_lag_days)
