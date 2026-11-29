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
