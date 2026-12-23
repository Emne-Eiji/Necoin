.PHONY: test build check sabotage
PY ?= python3

test:        ## THE single command: drift checks + the full suite
	$(PY) harness/schema_gen.py --check
	$(PY) harness/build.py --check
	$(PY) -m pytest

build:       ## regenerate schemas, headers, compiled prompts, token tables, migration diff
	$(PY) harness/schema_gen.py
	$(PY) harness/build.py
	$(PY) harness/make_agent_guide.py

check:       ## fail if any generated file differs from a rebuild
	$(PY) harness/schema_gen.py --check
	$(PY) harness/build.py --check

sabotage:    ## test-the-tests: break one control at a time, require the suite to notice
	$(PY) harness/sabotage.py
