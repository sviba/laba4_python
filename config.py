import os
from pathlib import Path
from dotenv import load_dotenv

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
load_dotenv(dotenv_path=ENV_PATH if ENV_PATH.exists() else None)

load_dotenv()


def load_config() -> dict:
    """Читает токен бота, URL API и путь к БД из окружения."""
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise ValueError("Не задан BOT_TOKEN в .env")

    rates_url = os.getenv(
        "RATES_API_URL",
        "https://open.er-api.com/v6/latest/USD",
    ).strip()
    db_path = os.getenv("DB_PATH", "bot_data.sqlite3").strip()

    return {
        "bot_token": token,
        "rates_api_url": rates_url,
        "db_path": db_path,
    }