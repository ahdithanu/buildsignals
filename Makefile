.PHONY: bench fallback-demo agent-status

PYTHON ?= python3

agent-status:
	$(PYTHON) scripts/agent_status.py

bench:
	$(PYTHON) eval/bench.py

fallback-demo:
	$(PYTHON) eval/fallback_demo.py
