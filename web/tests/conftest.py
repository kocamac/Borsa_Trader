import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Config  # noqa: E402
from app.server import create_app  # noqa: E402

SAMPLE = Path(__file__).resolve().parent / "fixtures" / "sample_report"


@pytest.fixture
def cfg(tmp_path):
    reports = tmp_path / "logs" / "reports"
    reports.mkdir(parents=True)
    return Config(data_dir=tmp_path, bind="127.0.0.1", fake_runner=True, fake_delay=0.05, fake_source=SAMPLE)


@pytest.fixture
def app(cfg):
    a = create_app(cfg, prices=None, fetch_text=lambda u: "", mcp_call=lambda t, a: "", background=False)
    return a
