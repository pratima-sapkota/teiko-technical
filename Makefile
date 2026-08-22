.PHONY: setup pipeline dashboard

PYTHON ?= python

setup:
	$(PYTHON) -m pip install -r requirements.txt

pipeline:
	$(PYTHON) -m teiko.pipeline

dashboard:
	$(PYTHON) -m teiko.dashboard.app
