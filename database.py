import sqlite3

DEFAULT_SETTINGS = {
    "currency": "RUB",
    "decimals": 2,
    "rate": 15.0,
}

CREATE_USER_SETTINGS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER PRIMARY KEY,
    currency TEXT NOT NULL DEFAULT 'RUB',
    decimals INTEGER NOT NULL DEFAULT 2,
    rate REAL NOT NULL DEFAULT 15.0
)
"""


def init_db(db_path: str) -> None:
    with sqlite3.connect(db_path) as conn:
        conn.execute(CREATE_USER_SETTINGS_TABLE_SQL)
        conn.commit()


def get_user_settings(db_path: str, user_id: int) -> dict:
    with sqlite3.connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT currency, decimals, rate
            FROM user_settings
            WHERE user_id = ?
            """,
            (user_id,),
        ).fetchone()

    if row is None:
        save_user_settings(db_path, user_id, DEFAULT_SETTINGS)
        return dict(DEFAULT_SETTINGS)

    return {
        "currency": row[0],
        "decimals": row[1],
        "rate": row[2],
    }


def save_user_settings(db_path: str, user_id: int, settings: dict) -> None:
    currency = str(settings.get("currency", DEFAULT_SETTINGS["currency"])).strip().upper()
    if not currency.isalpha() or len(currency) != 3:
        raise ValueError("Код валюты должен состоять из 3 латинских букв.")

    decimals = int(settings.get("decimals", DEFAULT_SETTINGS["decimals"]))
    if not 0 <= decimals <= 8:
        raise ValueError("Число знаков после запятой должно быть от 0 до 8.")

    rate = float(settings.get("rate", DEFAULT_SETTINGS["rate"]))
    if rate < 0:
        raise ValueError("Процентная ставка не может быть отрицательной.")

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO user_settings (user_id, currency, decimals, rate)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                currency = excluded.currency,
                decimals = excluded.decimals,
                rate = excluded.rate
            """,
            (user_id, currency, decimals, rate),
        )
        conn.commit()