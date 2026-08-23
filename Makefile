.PHONY: setup pipeline dashboard test

PYTHON ?= python3

setup:
	$(PYTHON) -m pip install -r requirements.txt

pipeline:
	$(PYTHON) -m teiko.pipeline

test:
	$(PYTHON) -m pip install -q -r requirements-test.txt
	$(PYTHON) -m pytest

dashboard:
	$(PYTHON) -m teiko.dashboard.app
