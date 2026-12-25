"""Deterministic research next steps from one read snapshot; no write path."""

import html
import re

from app.models.property_review import PropertyReview
from app.schemas.property_brief import PropertyBrief, PropertyBriefStep
from app.schemas.property_review import PropertyReviewResponse
from app.services.property_evidence import fingerprint
from app.services.property_evidence import view as evidence_view


def next_steps(evidence, review):
    steps = []

    def add(code, explanation, fact_key=None, claim_ids=()):
        steps.append(
            PropertyBriefStep(
                code=code, explanation=explanation, fact_key=fact_key, claim_ids=list(claim_ids)
            )
        )

    for fact in evidence.facts:
        if fact.status == "missing":
            add(
                "research_missing_fact",
                f"Research {fact.label.lower()} and record its source, property match and fact-as-of date. Missing is not a negative finding.",
                fact.fact_key,
            )
        elif fact.status == "conflict":
            ids = [claim_id for group in fact.values for claim_id in group.claim_ids]
            add(
                "resolve_apparent_difference",
                f"Compare the differing {fact.label.lower()} assertions against their sources, as-of dates and property matches. Do not pick a winner from recency alone.",
                fact.fact_key,
                ids,
            )
    if not evidence.coverage_complete:
        add(
            "review_incomplete_history",
            "The retained-claim display is incomplete. Review the additional evidence before concluding that a fact or conflict is absent.",
        )
    active = [claim for claim in evidence.claims if claim.withdrawn_at is None]
    warnings = [
        (
            "missing_reference",
            "record_source_reference",
            "Record a source link or document reference for these assertions; a recorded value alone is not source evidence.",
        ),
        (
            "missing_checked_date",
            "record_checked_date",
            "Record when these sources were checked; keep that date separate from when each fact was true.",
        ),
        (
            "unconfirmed_match",
            "confirm_property_match",
            "Confirm that these assertions refer to this property. Analyst matching is not independent verification.",
        ),
        (
            "recheck_due",
            "recheck_sources",
            "Consider rechecking these sources last checked more than 90 days ago. This reminder does not establish expiry or currentness.",
        ),
    ]
    for warning, code, explanation in warnings:
        ids = [claim.id for claim in active if warning in claim.warnings]
        if ids:
            add(code, explanation, claim_ids=ids)
    fit_status = evidence.recorded_fit.status
    if fit_status == "not_configured":
        add(
            "configure_buy_box",
            "Save the buyer's research criteria before interpreting property fit.",
        )
    elif fit_status == "unknown":
        add(
            "resolve_fit_unknowns",
            "Research the missing or unusable imported facts behind unknown fit checks. Evidence claims do not automatically replace imported inputs.",
        )
    elif fit_status == "excluded":
        add(
            "review_recorded_exclusions",
            "Review the stated-criteria exclusions against the original imported inputs. A research fit exclusion is not an underwriting verdict.",
        )
    for key in ("development", "financing"):
        item = getattr(evidence.coverage, key)
        if item.status == "not_connected":
            add(
                f"qualify_{key}_evidence",
                f"{key.capitalize()} evidence is not connected. Qualify separately scoped sources before relying on that coverage; this is not proof of no activity or no loans.",
            )
    if review.status == "follow_up":
        timing = (
            f"on {review.follow_up_date.isoformat()}"
            if review.follow_up_date
            else "after choosing an optional research date"
        )
        add(
            "review_follow_up",
            f"Review the workspace's manual follow-up {timing}. The review note is analyst input, not a completed task or contact; no reminder or outreach is sent.",
        )
    elif review.status == "unreviewed":
        add(
            "record_review_decision",
            "After reviewing fit and evidence, record the workspace's save, dismiss or follow-up decision and rationale.",
        )
    elif review.note:
        add(
            "review_recorded_rationale",
            "Read the workspace review note with its current disposition; it is analyst rationale, not verified evidence or completed outreach.",
        )
    return steps


def view(db, organization_id, property_id, read_contract):
    evidence = evidence_view(db, organization_id, property_id, read_contract)
    row = (
        db.query(PropertyReview)
        .filter_by(organization_id=organization_id, property_id=property_id)
        .first()
    )
    review = PropertyReviewResponse.model_validate(row) if row else PropertyReviewResponse()
    result = PropertyBrief(
        evidence=evidence,
        review=review,
        next_steps=next_steps(evidence, review),
        snapshot_fingerprint="",
    )
    result.snapshot_fingerprint = fingerprint(
        {
            "organization_id": organization_id,
            "property_id": property_id,
            "brief": result.model_dump(mode="json", exclude={"snapshot_fingerprint"}),
        }
    )
    return result


# Escape all ASCII Markdown punctuation except &, < and >, which become HTML
# entities afterward. URL punctuation is escaped too: references are plain text,
# never Markdown links or raw HTML. Embedded line breaks cannot create headings.
_MARKDOWN_PUNCTUATION = re.compile(r"([!\"#$%'()*+,\-./:;=?@\[\]\\^_`{|}~])")


def safe_text(value):
    if value is None:
        return "Not provided"
    text = str(value)
    text = "".join(f"\\u{ord(char):04x}" if ord(char) < 32 else char for char in text)
    return html.escape(_MARKDOWN_PUNCTUATION.sub(r"\\\1", text), quote=False)


def _data_lines(value, level=0):
    prefix = "  " * level
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, (dict, list)):
                yield f"{prefix}- {safe_text(key)}:"
                yield from _data_lines(item, level + 1)
            else:
                yield f"{prefix}- {safe_text(key)}: {safe_text(item)}"
    elif isinstance(value, list):
        if not value:
            yield f"{prefix}- None recorded in this displayed snapshot"
        for index, item in enumerate(value, 1):
            if isinstance(item, (dict, list)):
                yield f"{prefix}- Item {index}:"
                yield from _data_lines(item, level + 1)
            else:
                yield f"{prefix}- {safe_text(item)}"


def _evidence_summary_lines(evidence):
    statuses = {
        "recorded": "Recorded value",
        "missing": "Missing fact",
        "conflict": "Apparent conflicting recorded values",
        "incomplete": "Incomplete evidence",
    }
    claims = {claim.id: claim for claim in evidence.claims}
    yield ""
    yield "## Evidence summary"
    yield ""
    yield "Values below are recorded assertions, not verified property truth. Sources are associated with each displayed value; dates or uncertain matches may explain differences."
    if not evidence.coverage_complete:
        yield "The displayed history is incomplete; it cannot establish that a value or conflict is absent."
    for fact in evidence.facts:
        yield ""
        yield f"### {safe_text(fact.label)}"
        yield ""
        yield f"Status: {statuses[fact.status]}"
        if not fact.values:
            yield "No recorded value is shown."
        for group in fact.values:
            yield f"- Recorded value: {safe_text(group.value)}"
            for claim_id in group.claim_ids:
                claim = claims.get(claim_id)
                if claim is None:
                    yield f"  - Source claim unavailable in the displayed history: {safe_text(claim_id)}"
                    continue
                origin = (
                    "Imported CSV row association; not field-level verification"
                    if claim.origin == "csv_import"
                    else "Manually recorded assertion"
                )
                match = (
                    "Unconfirmed"
                    if claim.property_match == "unconfirmed"
                    else "Analyst asserted; not independently verified"
                )
                yield f"  - Source name: {safe_text(claim.source_name)}; reference: {safe_text(claim.source_reference)}"
                yield f"    Date checked: {safe_text(claim.checked_date)}; fact as of: {safe_text(claim.as_of_date)}; property match: {match}."
                yield f"    Association: {origin}; claim: {safe_text(claim.id)}."
    yield ""
    yield "Withdrawn assertions are excluded from active comparison and preserved with their original sources, dates and withdrawal reasons in the full snapshot below."


def markdown(snapshot):
    evidence = snapshot.evidence
    review = snapshot.review
    lines = [
        "# Property research brief",
        "",
        "Recorded research only. Evidence is unreviewed and not independently verified.",
        "This is not an underwriting verdict, seller-intent score or proof of source currentness.",
        "",
        f"Property: {safe_text(evidence.property.address)}",
        f"As-of date: {safe_text(evidence.as_of_date.isoformat())}",
        f"Brief method: {safe_text(snapshot.method)}",
        f"Brief snapshot: {snapshot.snapshot_fingerprint}",
        f"Evidence snapshot: {evidence.snapshot_fingerprint}",
        f"Read contract: {safe_text(evidence.read_contract)}",
        "",
        "## Recorded buyer fit",
        "",
        "Basis: original imported property facts and the saved criteria version. Competing evidence is not promoted into these inputs.",
        f"Fit status: {safe_text(evidence.recorded_fit.status)}",
        f"Saved criteria version: {safe_text(evidence.recorded_fit.buy_box_version)}",
    ]
    for check in evidence.recorded_fit.checks:
        lines.append(
            f"- {safe_text(check.criterion)}: {safe_text(check.status)} — {safe_text(check.explanation)}"
        )
    lines.extend(_evidence_summary_lines(evidence))
    lines += [
        "",
        "## Workspace review disposition",
        "",
        f"Status: {safe_text(review.status)}; version: {review.version}",
        f"Review note: {safe_text(review.note)}",
        f"Follow-up date: {safe_text(review.follow_up_date)}",
        "Review choices and notes are analyst workflow, not evidence verification or completed outreach.",
        "",
        "## Suggested next research steps",
        "",
    ]
    for step in snapshot.next_steps:
        lines.append(f"- {safe_text(step.code)}: {safe_text(step.explanation)}")
    lines += [
        "",
        "## Coverage and limits",
        "",
        f"Development: {safe_text(evidence.coverage.development.explanation)}",
        f"Financing: {safe_text(evidence.coverage.financing.explanation)}",
        f"Displayed evidence coverage complete: {str(evidence.coverage_complete).lower()}",
        "Source-check dates and fact-as-of dates are distinct analyst assertions. The 90-day check reminder proves neither expiry nor currentness.",
        "Apparent differences can reflect dates or uncertain property matches. Withdrawn originals remain in history; recency selects no winner.",
        "This is a current recorded snapshot, not historical known-then reconstruction or a tamper-proof audit ledger. No source was fetched or task scheduled.",
        "",
        "## Full snapshot: sources, conflicts, missing facts and retained history",
        "",
    ]
    lines.extend(_data_lines(snapshot.model_dump(mode="json")))
    return "\n".join(lines) + "\n"
