from __future__ import annotations

import aiohttp


class RatesApiError(Exception):
    # Ошибка получения или обработки курсов валют от внешнего API.
    pass

DEFAULT_API_URL = "https://open.er-api.com/v6/latest/{base}"
DEFAULT_TIMEOUT_SECONDS = 8.0


async def fetch_rates(
    base_currency: str = "RUB",
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    api_url_template: str = DEFAULT_API_URL,
) -> dict[str, float]:
    base = base_currency.strip().upper()
    if not base or not base.isalpha() or len(base) != 3:
        raise RatesApiError(f"Некорректный код базовой валюты: {base_currency!r}")

    url = api_url_template.format(base=base)
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    try:
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as response:
                if response.status != 200:
                    raise RatesApiError(
                        f"Сервис курсов вернул HTTP-статус {response.status}."
                    )
                payload = await response.json(content_type=None)
    except aiohttp.ClientError as exc:
        raise RatesApiError("Не удалось подключиться к сервису курсов валют.") from exc
    except TimeoutError as exc:
        raise RatesApiError("Превышено время ожидания ответа от API курсов.") from exc
    except ValueError as exc:
        raise RatesApiError("Ответ API курсов пришёл в некорректном формате.") from exc

    if not isinstance(payload, dict) or payload.get("result") != "success":
        raise RatesApiError("API курсов вернул неуспешный статус.")

    rates = payload.get("rates")
    if not isinstance(rates, dict) or not rates:
        raise RatesApiError("В ответе API отсутствуют данные о курсах.")

    parsed_rates: dict[str, float] = {}
    for code, rate in rates.items():
        if isinstance(code, str) and isinstance(rate, (int, float)) and rate > 0:
            parsed_rates[code.upper()] = float(rate)

    if not parsed_rates:
        raise RatesApiError("Не удалось распознать ни один курс валюты.")

    return parsed_rates


def convert_amount(
    amount: float,
    from_currency: str,
    to_currency: str,
    rates_from_base: dict[str, float],
    base_currency: str = "RUB",
) -> float:
    if amount < 0:
        raise RatesApiError("Сумма для конвертации не может быть отрицательной.")

    src = from_currency.strip().upper()
    dst = to_currency.strip().upper()
    base = base_currency.strip().upper()

    if src == dst:
        return round(amount, 2)

    if src == base:
        if dst not in rates_from_base:
            raise RatesApiError(f"Валюта {dst} отсутствует в полученных курсах.")
        result = amount * rates_from_base[dst]
    elif dst == base:
        if src not in rates_from_base:
            raise RatesApiError(f"Валюта {src} отсутствует в полученных курсах.")
        result = amount / rates_from_base[src]
    else:
        if src not in rates_from_base or dst not in rates_from_base:
            raise RatesApiError(f"Не удалось найти курсы для пары {src} -> {dst}.")
        amount_in_base = amount / rates_from_base[src]
        result = amount_in_base * rates_from_base[dst]

    return round(result, 2)