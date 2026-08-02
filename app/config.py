from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    xai_api_key: str = ""
    xai_model: str = "grok-4.5"
    xai_base_url: str = "https://api.x.ai/v1"

    app_secret_key: str = "dev-only-change-me"
    trading_mode: str = "paper"  # paper | live
    host: str = "127.0.0.1"
    port: int = 8787
    database_path: str = "data/trader.db"

    max_position_pct: float = 0.10
    max_open_positions: int = 5
    daily_loss_limit_pct: float = 0.05
    min_confidence: float = 0.55
    default_quote: str = "USDT"
    starting_equity: float = 10_000.0
    cycle_interval_minutes: int = 0
    walletconnect_project_id: str = ""

    # Default universe for MVP
    symbols: str = "BTC/USDT,ETH/USDT,SOL/USDT,BNB/USDT,XRP/USDT,EGLD/USDT"

    @property
    def symbol_list(self) -> list[str]:
        return [s.strip() for s in self.symbols.split(",") if s.strip()]

    @property
    def db_path(self) -> Path:
        p = Path(self.database_path)
        if not p.is_absolute():
            p = ROOT / p
        return p

    @property
    def is_live(self) -> bool:
        return self.trading_mode.lower() == "live"

    @property
    def has_xai(self) -> bool:
        return bool(self.xai_api_key and self.xai_api_key != "xai-your-key-here")


@lru_cache
def get_settings() -> Settings:
    return Settings()
