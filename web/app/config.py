"""Ortamdan okunan ayarlar. Anahtar ve parola değerleri hiçbir yere yazdırılmaz."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
KEY_NAMES = ("ANTHROPIC_API_KEY", "OPENAI_API_KEY", "FRED_API_KEY", "EVDS_API_KEY", "ALPHA_VANTAGE_API_KEY")


@dataclass
class Config:
    data_dir: Path
    bind: str = "127.0.0.1"
    password: str = ""
    fake_runner: bool = False
    fake_delay: float = 0.4
    fake_source: Path | None = None
    borsa_url: str = ""
    cli: tuple[str, ...] = ("tradingagents",)
    secure_cookie: bool = False
    daily_limit_default: int = 10
    queue_max: int = 5
    env: dict = field(default_factory=dict)

    @property
    def web_dir(self) -> Path:
        return self.data_dir / "web"

    @property
    def db_path(self) -> Path:
        return self.web_dir / "web.sqlite"

    @property
    def jobs_dir(self) -> Path:
        return self.web_dir / "jobs"

    @property
    def reports_dir(self) -> Path:
        return self.data_dir / "logs" / "reports"

    @property
    def run_logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache" / "borsa_mcp"

    @property
    def health_url(self) -> str:
        base = self.borsa_url.rstrip("/")
        return base[: -len("/mcp")] + "/health" if base.endswith("/mcp") else base + "/health"


def from_env(environ=None) -> Config:
    e = dict(os.environ if environ is None else environ)
    fake_src = e.get("WEB_FAKE_SOURCE")
    return Config(
        data_dir=Path(e.get("WEB_DATA_DIR") or "/home/appuser/.tradingagents"),
        bind=(e.get("WEB_BIND") or "127.0.0.1").strip(),
        password=e.get("WEB_PASSWORD", ""),
        fake_runner=e.get("WEB_FAKE_RUNNER", "") in ("1", "true", "yes"),
        fake_delay=float(e.get("WEB_FAKE_DELAY") or 0.4),
        fake_source=Path(fake_src) if fake_src else None,
        borsa_url=e.get("BORSA_MCP_URL", ""),
        secure_cookie=e.get("WEB_SECURE_COOKIE", "") in ("1", "true"),
        env=e,
    )


def check_bind(cfg: Config) -> None:
    """Parola yokken ve adres yerel değilken servis açılmayı reddeder."""
    if not cfg.password and cfg.bind not in LOOPBACK:
        raise SystemExit(
            f"WEB_BIND={cfg.bind} yerel bir adres değil ve WEB_PASSWORD tanımlı değil: servis açılmıyor. "
            "Ağa açmak için kök .env dosyasına WEB_PASSWORD ekleyin."
        )


def keys_present(cfg: Config) -> dict[str, bool]:
    return {name: bool(cfg.env.get(name)) for name in KEY_NAMES}
