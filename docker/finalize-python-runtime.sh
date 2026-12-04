#!/bin/sh
# Run after the last wheel install in each modern server or demo runtime.
set -eu
python -m pip check
python -m pip uninstall -y pip
python -c 'import ensurepip, pathlib, shutil; shutil.rmtree(pathlib.Path(ensurepip.__file__).parent)'
