PYTHON ?= python3
PY := .venv/bin/python

.PHONY: setup check verify verify-full

setup:
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -q --upgrade pip
	$(PY) -m pip install -q -r requirements.txt

check:
	bash env_check.sh

verify: check
	$(PY) src/verify_repos.py

verify-full: check
	$(PY) src/verify_repos.py --full
