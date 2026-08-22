.PHONY: setup pipeline dashboard

setup:
	python -m pip install -r requirements.txt

pipeline:
	python -m teiko.pipeline

dashboard:
	@echo "Not implemented yet"
