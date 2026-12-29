from types import SimpleNamespace

import pytest

from app.services import memo_service
from app.services.scoring_service import deterministic_score_payload, score_interpretation


def deal(**values):
    defaults = dict(id="synthetic", name="SYNTHETIC property", address=None, city=None,
                    state=None, zip_code=None, property_type="multifamily", units=24,
                    sq_ft=None, year_built=None, asking_price=None, contacts=[], assumptions=None,
                    outputs=None, activities=[], signals=[], source=None, score=90, risk_level=None, status=None)
    return SimpleNamespace(**(defaults | values))


def test_recorded_zero_is_not_missing_or_investment_risk():
    result = score_interpretation(deal(asking_price=0, outputs=SimpleNamespace(noi=0, dscr=None, cap_rate=0)))
    completeness = result["recorded_completeness"]
    assert {"asking_price", "noi", "cap_rate"} <= set(completeness["observed_zero_fields"])
    assert "dscr" in completeness["missing_fields"]
    assert "noi" not in completeness["missing_fields"]
    assert result["investment_risk_status"] == "not_assessed"
    assert result["economic_attractiveness_status"] == "not_assessed"
    assert completeness["evidence_status"] == "recorded_not_independently_verified"


@pytest.mark.parametrize("score", [None, 0, 35, 55, 75, 100])
def test_legacy_memo_never_turns_score_into_buy_recommendation(score):
    content = memo_service.generate_memo_content(deal(score=score))
    assert "Strong Buy" not in content
    assert "Conditional Buy" not in content
    assert "Investment decision not assessed" in content
    assert "not evidence of adverse economics" in content


def test_customer_memo_never_calls_model_even_when_configured(monkeypatch):
    from app.services import llm_client
    monkeypatch.setattr(llm_client, 'is_openrouter_configured', lambda: True)
    monkeypatch.setattr(llm_client, 'get_default_llm_client', lambda: pytest.fail('customer memo must not call model'))
    content = memo_service.generate_memo_content_with_llm(deal())
    assert 'Strong Buy' not in content
    assert 'Investment decision not assessed' in content


def test_legacy_numeric_rubric_is_unchanged():
    result = deterministic_score_payload(dict(asking_price=1_000_000, units=10,
                                            contacts_count=0, has_assumptions=False, year_built=2000))
    assert result['score'] == 40
    assert result['risk_level'] == 'medium'  # Deprecated rubric band, retained for compatibility.


def test_explanation_read_is_tenant_scoped_and_does_not_score(client):
    account = client.post('/auth/register', json={'email':'trust-semantics@example.com', 'password':'E2ePassw0rd!', 'full_name':'Synthetic'}).json()
    headers = {'Authorization': 'Bearer '+account['access_token']}
    created = client.post('/deals', headers=headers, json={'name':'SYNTHETIC unknown inputs'}).json()
    response = client.get(f"/deals/{created['id']}/score-explanation", headers=headers)
    assert response.status_code == 200
    assert response.json()['legacy_score'] is None
    assert response.json()['investment_risk_status'] == 'not_assessed'
    assert client.get(f"/deals/{created['id']}", headers=headers).json()['score'] is None
    other = client.post('/auth/register', json={'email':'trust-outsider@example.com', 'password':'E2ePassw0rd!', 'full_name':'Other'}).json()
    assert client.get(f"/deals/{created['id']}/score-explanation", headers={'Authorization':'Bearer '+other['access_token']}).status_code == 404


def test_memo_labels_total_project_cost_without_changing_financial_values():
    outputs = SimpleNamespace(total_project_cost=1_550_000, noi=100_000, cap_rate=.06,
                              dscr=1.4, cash_on_cash=.08, irr=.1, equity_multiple=1.5,
                              net_cash_flow=50_000, exit_value=2_000_000, profit=100_000)
    content = memo_service.generate_memo_content(deal(outputs=outputs))
    assert '**Total project cost:** $1,550,000.00' in content
    assert '**Purchase Price:** $1,550,000.00' not in content
    assert outputs.total_project_cost == 1_550_000
