.PHONY: deps test deb
deps:
	python3 packaging/build.py --deps
test: deps
	PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src:work/lib$${PYTHONPATH:+:$$PYTHONPATH} python3 -m unittest discover -s tests -v
deb: test
	python3 packaging/build.py
