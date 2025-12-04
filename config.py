import os
from dataclasses import dataclass
from functools import lru_cache

from dotenv import load_dotenv

# Подгружаем переменные из .env
load_dotenv()


@dataclass
class Settings:
    # Telegram
    telegram_bot_token: str

    # OpenRouter
    openrouter_api_key: str
    openrouter_api_url: str = "https://openrouter.ai/api/v1"
    openrouter_model_candidates: list[str] | None = None
    free_model_cache_ttl: int = 600  # в секундах

    # Database
    db_path: str = "./data/bot.db"

    # Logging
    log_level: str = "INFO"


@lru_cache()
def get_settings() -> Settings:
    """Единая точка получения настроек по всему проекту."""
    models_raw = os.getenv("OPENROUTER_MODEL_CANDIDATES", "")
    models = [m.strip() for m in models_raw.split(",") if m.strip()]

    return Settings(
        telegram_bot_token=os.environ["TELEGRAM_BOT_TOKEN"],
        openrouter_api_key=os.environ["OPENROUTER_API_KEY"],
        openrouter_api_url=os.getenv("OPENROUTER_API_URL", "https://openrouter.ai/api/v1"),
        openrouter_model_candidates=models or None,
        free_model_cache_ttl=int(os.getenv("FREE_MODEL_CACHE_TTL", "600")),
        db_path=os.getenv("DB_PATH", "./data/bot.db"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
    )
