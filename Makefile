PYTHON ?= .venv/bin/python
WHEEL_DIR ?= dist/wheels

.PHONY: wheels
wheels:
	PIP_NO_INDEX=1 "$(PYTHON)" -m scripts.release.build_sdk --no-build-isolation \
		--output-dir "$(WHEEL_DIR)" --packages coyote-core coyote-server
