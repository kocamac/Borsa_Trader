#!/bin/sh
# Calistirma: docker run --rm -v "<TradingAgents>:/src:ro" python:3.13-slim sh /src/../docker/... (bkz. RAPOR)
set -e
cp -r /src /tmp/w && cd /tmp/w && rm -rf .git
pip install -q ".[dev]" 2>&1 | tail -2
python -m pytest -q -p no:cacheprovider "$@"
