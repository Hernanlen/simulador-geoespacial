from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    database_url: str = "postgresql+psycopg://geo:geo@127.0.0.1:55432/geo"
    redis_url: str = "redis://127.0.0.1:6380/0"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:4b"
    # En CPU el modelo local puede tardar más de un minuto.
    ollama_timeout: float = 240
    web_origin: str = "http://localhost:5180"
    cookie_secure: bool = False
    alerts_every_hours: float = 6


settings = Settings()
