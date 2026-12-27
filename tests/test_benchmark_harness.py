from __future__ import annotations

import csv
import json

from app.services.scoring_service import score_rubric_text
from eval import bench


def test_prompt_extraction_is_byte_identical_to_inlined_prompts():
    """Versioning prompts into eval/prompts/*.v1.txt must not change the bytes
    sent to models. These literals are the prompts as they were inlined in
    _prompt() before extraction; keep this test if you add a new version."""

    expected_score_system = (
        "You score commercial real-estate deals. Return only JSON with keys "
        "score, risk_level, and breakdown. Score must be 0-100. risk_level "
        "must be low for score >= 70, medium for score >= 40 and < 70, "
        f"otherwise high. Use this rubric exactly: {score_rubric_text()}. "
        "For each breakdown item return max and earned."
    )
    expected_enrich_system = (
        "You enrich commercial real-estate deal records. Return only JSON with "
        "property_type, units, sq_ft, year_built, asking_price, address, city, "
        "state, zip_code. Preserve known values. Use null when evidence is missing."
    )
    expected_memo_system = (
        "You are BuildSignals' real-estate investment memo analyst. Return only "
        "markdown. Include Executive Summary, Property Overview, Risk Assessment, "
        "and Recommendation. Do not invent unavailable facts."
    )

    score_system, score_user = bench._prompt(  # noqa: SLF001
        {"task": "score", "input": {"units": 10}}
    )
    enrich_system, enrich_user = bench._prompt(  # noqa: SLF001
        {"task": "enrich", "input": {"units": 10}}
    )
    memo_system, memo_user = bench._prompt(  # noqa: SLF001
        {"task": "memo", "input": {"units": 10}}
    )

    assert score_system == expected_score_system
    assert enrich_system == expected_enrich_system
    assert memo_system == expected_memo_system
    assert score_user == 'Score this deal JSON:\n{"units": 10}'
    assert enrich_user == 'Enrich this deal JSON:\n{"units": 10}'
    assert memo_user == 'Generate a concise memo from this deal JSON:\n{"units": 10}'


def test_golden_set_loads_and_covers_adversarial_cases():
    rows = bench._load_jsonl(bench.GOLDEN_PATH)  # noqa: SLF001
    ids = {row["id"] for row in rows}

    # Original seeds preserved.
    assert "score_seed_parkview" in ids
    # New adversarial coverage present with provenance.
    assert "score_adv_boundaries" in ids
    assert "enrich_adv_mostly_null" in ids
    assert "memo_adv_cap_not_provided" in ids
    for row in rows:
        if "_adv_" in row["id"]:
            assert row["source"] == "synthetic"
            assert row["intent"]


def test_deterministic_arm_passes_new_score_rows():
    rows = {
        row["id"]: row
        for row in bench._load_jsonl(bench.GOLDEN_PATH)  # noqa: SLF001
        if row["task"] == "score" and "_adv_" in row["id"]
    }
    assert rows, "expected adversarial score rows"
    for row in rows.values():
        result = bench._run_one(None, "deterministic", row, 1)  # noqa: SLF001
        assert result.passed is True, row["id"]


def test_load_models_includes_deterministic_arm_and_pinned_haiku():
    models = bench._load_models(bench.MODELS_PATH)  # noqa: SLF001

    assert models[0] == "deterministic"
    assert "anthropic/claude-haiku-5.5" in models
    assert "~anthropic/claude-haiku-latest" not in models


def test_deterministic_benchmark_arm_uses_no_api_call():
    example = {
        "id": "score_case",
        "task": "score",
        "input": {
            "asking_price": 42_000_000,
            "units": 240,
            "contacts_count": 2,
            "has_assumptions": True,
            "year_built": 2015,
        },
        "expected": {
            "score": 60,
            "risk_level": "medium",
            "breakdown": {
                "has_asking_price": {"earned": 10},
                "price_per_unit_or_sqft": {"earned": 20},
                "has_contacts": {"earned": 10},
                "has_assumptions": {"earned": 10},
                "year_built_after_1970": {"earned": 10},
            },
        },
    }

    result = bench._run_one(None, "deterministic", example, 1)  # noqa: SLF001

    assert result.status == "ok"
    assert result.passed is True
    assert result.strict_parse is True
    assert result.cost == 0
    assert result.provider == "local"


def test_api_error_rows_are_separate_from_check_failures():
    example = {"id": "memo_case", "task": "memo", "input": {}, "expected": {"contains": ["x"]}}

    class FailingClient:
        def chat_completion(self, **_kwargs):
            raise RuntimeError("provider down")

    result = bench._run_one(FailingClient(), "openai/gpt-4o-mini", example, 1)  # noqa: SLF001

    assert result.status == "api_error"
    assert result.passed is False
    assert result.error == "RuntimeError: provider down"


def test_api_error_text_is_redacted_before_results_are_written():
    example = {"id": "memo_case", "task": "memo", "input": {}, "expected": {"contains": ["x"]}}

    class SensitiveProviderError(Exception):
        def __str__(self):
            return (
                "user_id='user_SyntheticRedactionFixture123' "
                "visit https://openrouter.ai/workspaces/default/keys/abc123"
            )

    class FailingClient:
        def chat_completion(self, **_kwargs):
            raise SensitiveProviderError()

    result = bench._run_one(FailingClient(), "openai/gpt-4o-mini", example, 1)  # noqa: SLF001

    assert "user_SyntheticRedactionFixture123" not in result.error
    assert "https://openrouter.ai/workspaces/default/keys/abc123" not in result.error
    assert "user_id=" in result.error
    assert "user_[REDACTED]" in result.error
    assert "[REDACTED_KEY_URL]" in result.error


def test_csv_truncates_actual_and_full_jsonl_keeps_full_output(tmp_path, monkeypatch):
    csv_path = tmp_path / "results.csv"
    full_path = tmp_path / "results_full.jsonl"
    monkeypatch.setattr(bench, "RESULTS_CSV", csv_path)
    monkeypatch.setattr(bench, "RESULTS_FULL", full_path)
    result = bench.EvalResult(
        model="deterministic",
        example_id="memo_case",
        task="memo",
        run=1,
        status="check_fail",
        passed=False,
        strict_parse=None,
        expected="{}",
        actual="x" * 500,
        full_actual="x" * 900,
        resolved_model="deterministic",
        provider="local",
        latency_ms=0,
        cost=0,
        error=None,
        ungrounded_numbers="[]",
    )

    bench._write_csv([result])  # noqa: SLF001
    bench._write_full_jsonl([result])  # noqa: SLF001

    with csv_path.open() as handle:
        row = next(csv.DictReader(handle))
    assert "full_actual" not in row
    assert len(row["actual"]) == 500

    full_row = json.loads(full_path.read_text())
    assert full_row["full_actual"] == "x" * 900


def test_memo_rows_report_ungrounded_numbers_without_affecting_pass_status():
    example = {
        "id": "memo_case",
        "task": "memo",
        "input": {
            "name": "Main Street Retail",
            "asking_price": 42000000,
            "score": 82.5,
            "notes": "95% occupied with 12 suites.",
        },
        "expected": {"contains": ["Main Street Retail", "Recommendation"]},
    }

    result = bench._result_from_content(  # noqa: SLF001
        model="deterministic",
        example=example,
        run=1,
        expected="{}",
        content=(
            "## Executive Summary\n"
            "Main Street Retail is offered at $42,000,000 and is 95% occupied.\n"
            "## Recommendation\n"
            "Review the 24-month rollover schedule."
        ),
        resolved_model="deterministic",
        provider="local",
        latency_ms=0,
        cost=0,
    )

    assert result.passed is True
    assert json.loads(result.ungrounded_numbers) == ["24"]
