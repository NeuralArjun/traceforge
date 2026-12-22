"""Environment-driven configuration. Every setting is read from TRACEFORGE_* or `.env`."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]
ROOT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="TRACEFORGE_", env_file=(ROOT_DIR / ".env"), extra="ignore"
    )

    data_dir: Path = ROOT_DIR / "data"
    generated_dir: Path = ROOT_DIR / "generated_sdks"
    static_dir: Path = ROOT_DIR / "frontend" / "dist"
    database_url: str = ""
    redis_url: str = ""
    secret_key: SecretStr = SecretStr("")
    use_keyring: bool = True

    allow_registration: bool = True
    session_hours: int = 12
    cookie_secure: bool = False
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    # Comma separated host:port pairs that may resolve to private/loopback addresses.
    # Empty by default so nothing on the local network is reachable.
    local_targets: str = ""
    requests_per_minute: int = 120
    max_body_bytes: int = 512_000
    browser_headless: bool = True
    max_browser_sessions: int = 3

    local_only: bool = False
    anthropic_api_key: SecretStr = Field(SecretStr(""), validation_alias="ANTHROPIC_API_KEY")
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_model: str = "claude-opus-5-6"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.1"

    osv_url: str = "https://api.osv.dev"
    sandbox_timeout: int = 120

    @property
    def db_url(self) -> str:
        return self.database_url or f"sqlite:///{(self.data_dir / 'traceforge.db').as_posix()}"

    @property
    def local_target_set(self) -> set[tuple[str, int]]:
        pairs: set[tuple[str, int]] = set()
        for item in filter(None, (p.strip() for p in self.local_targets.split(","))):
            host, _, port = item.rpartition(":")
            if host and port.isdigit():
                pairs.add((host.strip("[]").lower(), int(port)))
        return pairs


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings
