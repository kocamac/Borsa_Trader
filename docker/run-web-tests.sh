cp -r /src /tmp/w && cd /tmp/w && pip install -q -r requirements-dev.txt >/dev/null 2>&1 && pytest -q -x tests -W ignore 2>&1 | grep -B30 "Error" | head -60; pytest -q tests -W ignore 2>&1 | tail -8
