.PHONY: install test reproduce demo check

install:
	pip install -r requirements.txt

test:
	python -m pytest -q

check:
	python -m raiflow check-config

reproduce:
	cd experiments && python run_all.py

demo:
	python -m raiflow demo --db raiflow.db
