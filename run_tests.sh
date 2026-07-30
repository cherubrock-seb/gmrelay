#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export PYTHONDONTWRITEBYTECODE=1
python3 -m py_compile gmrelay.py
python3 tests/test_gmrelay_tf.py
python3 tests/test_gmrelay_full_pair.py
python3 gmrelay.py --version
