PYTHON ?= .venv/bin/python
WHEEL_DIR ?= dist/wheels
ATLAS_ARTIFACT ?= .release/atlas

.PHONY: wheels wheels-hop wheel-core wheel-server wheel-relay wheel-demo wheel-atlas
wheels: wheels-hop wheel-relay wheel-demo wheel-atlas

wheels-hop: wheel-core wheel-server

wheel-core wheel-server wheel-relay wheel-demo:
	PIP_NO_INDEX=1 "$(PYTHON)" -m scripts.release.build_sdk --no-build-isolation \
		--output-dir "$(WHEEL_DIR)" --packages coyote-$(@:wheel-%=%)

wheel-atlas:
	PIP_NO_INDEX=1 "$(PYTHON)" -m scripts.release.build_sdk --no-build-isolation \
		--output-dir "$(WHEEL_DIR)" --packages coyote-atlas --atlas-artifact "$(ATLAS_ARTIFACT)"

.PHONY: test-routine
test-routine:
	"$(PYTHON)" -m pytest -q --cov --cov-config=.coveragerc --cov-report=term:skip-covered \
		core/tests/smoke core/tests/unit/workflows core/tests/unit/reporting \
		core/tests/unit/test_ingest*.py core/tests/unit/test_internal_ingest_service.py \
		api/tests adapters/mongo/tests services/relay/tests services/demo/tests \
		tests/smoke tests/integration/http tests/integration/reporting \
		tests/integration/test_mongo_repository_extended_contracts.py
