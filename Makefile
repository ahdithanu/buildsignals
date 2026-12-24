.PHONY: bench fallback-demo agent-status

PYTHON ?= python3

agent-status:
	$(PYTHON) scripts/agent_status.py

bench:
	python eval/bench.py

fallback-demo:
	python eval/fallback_demo.py

# Synthetic, local watchlist acceptance; no external calls or production target.
.PHONY: test-loan-watchlist test-loan-watchlist-postgres
test-loan-watchlist:
	OPENROUTER_API_KEY= REDIS_URL= $(PYTHON) -m pytest -q tests/test_loan_watchlist.py tests/test_deals.py tests/test_underwriting.py tests/test_data_erasure.py
	npm test -- --run src/test/loan-watchlist.test.tsx
	npm run typecheck

test-loan-watchlist-postgres:
	$(PYTHON) scripts/test_loan_watchlist_postgres.py

.PHONY: test-loan-watchlist-browser
test-loan-watchlist-browser:
	PYTHON=$(PYTHON) E2E_API_PORT=8203 E2E_WEB_PORT=8204 npm run e2e -- e2e/tests/loan-watchlist.spec.ts
