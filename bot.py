from __future__ import annotations

import asyncio
import logging
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup

from config import load_config
from database import get_user_settings, init_db, save_user_settings
from finance import FinanceInputError, calc_deposit, calc_loan, parse_number
from rates_api import RatesApiError, convert_amount, fetch_rates

logging.basicConfig(level=logging.INFO)
router = Router()


class CalcStates(StatesGroup):
    loan_amount = State()
    loan_rate = State()
    loan_months = State()

    deposit_amount = State()
    deposit_rate = State()
    deposit_months = State()
    deposit_topup = State()

    convert_amount_state = State()
    convert_target = State()

    settings_field = State()
    settings_value = State()


def main_menu_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Кредит"), KeyboardButton(text="Вклад")],
            [KeyboardButton(text="Курс валют"), KeyboardButton(text="Настройки")],
        ],
        resize_keyboard=True,
    )


def settings_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="Валюта"), KeyboardButton(text="Знаки после запятой")],
            [KeyboardButton(text="Ставка по умолчанию"), KeyboardButton(text="Назад")],
        ],
        resize_keyboard=True,
    )


def fmt_money(value: float, decimals: int) -> str:
    return f"{value:.{decimals}f}"


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext, db_path: str) -> None:
    await state.clear()
    user_id = message.from_user.id if message.from_user else 0
    settings = get_user_settings(db_path, user_id)
    await message.answer(
        "Финансовый калькулятор готов к работе.\n"
        f"Текущие настройки: валюта {settings['currency']}, "
        f"знаков после запятой: {settings['decimals']}, "
        f"ставка по умолчанию: {settings['rate']}%.\n\n"
        "Команды: /loan, /deposit, /rate, /settings, /cancel",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("cancel"))
@router.message(F.text.casefold() == "отмена")
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=main_menu_keyboard())


@router.message(Command("loan"))
@router.message(F.text == "Кредит")
async def start_loan(message: Message, state: FSMContext) -> None:
    await state.set_state(CalcStates.loan_amount)
    await message.answer("Введите сумму кредита:")


@router.message(CalcStates.loan_amount)
async def process_loan_amount(message: Message, state: FSMContext) -> None:
    try:
        amount = parse_number(message.text or "", "сумма кредита")
    except FinanceInputError as exc:
        await message.answer(f"{exc} Повторите ввод:")
        return

    await state.update_data(loan_amount=amount)
    await state.set_state(CalcStates.loan_rate)
    await message.answer("Введите годовую процентную ставку, % (например, 15):")


@router.message(CalcStates.loan_rate)
async def process_loan_rate(message: Message, state: FSMContext) -> None:
    try:
        rate = parse_number(message.text or "", "процентная ставка", allow_zero=True)
    except FinanceInputError as exc:
        await message.answer(f"{exc} Повторите ввод:")
        return

    await state.update_data(loan_rate=rate)
    await state.set_state(CalcStates.loan_months)
    await message.answer("Введите срок кредита в месяцах:")


@router.message(CalcStates.loan_months)
async def process_loan_months(message: Message, state: FSMContext, db_path: str) -> None:
    try:
        months_raw = parse_number(message.text or "", "срок в месяцах")
        months = int(months_raw)
        if months != months_raw or months <= 0:
            raise FinanceInputError("Срок должен быть целым положительным числом.")

        data = await state.get_data()
        res = calc_loan(
            principal=data["loan_amount"],
            annual_rate=data["loan_rate"],
            months=months,
        )
    except FinanceInputError as exc:
        await message.answer(f"{exc} Повторите ввод:")
        return

    user_id = message.from_user.id if message.from_user else 0
    settings = get_user_settings(db_path, user_id)
    dec = settings["decimals"]
    cur = settings["currency"]

    await state.clear()
    await message.answer(
        f"Кредит ({months} мес., ставка {data['loan_rate']}%):\n"
        f"• Ежемесячный платёж: {fmt_money(res.monthly_payment, dec)} {cur}\n"
        f"• Общая сумма выплат: {fmt_money(res.total_payment, dec)} {cur}\n"
        f"• Переплата: {fmt_money(res.overpayment, dec)} {cur}",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("deposit"))
@router.message(F.text == "Вклад")
async def start_deposit(message: Message, state: FSMContext) -> None:
    await state.set_state(CalcStates.deposit_amount)
    await message.answer("Введите начальную сумму вклада (можно 0):")


@router.message(CalcStates.deposit_amount)
async def process_deposit_amount(message: Message, state: FSMContext) -> None:
    try:
        amount = parse_number(message.text or "", "сумма вклада", allow_zero=True)
    except FinanceInputError as exc:
        await message.answer(f"{exc} Повторите ввод:")
        return

    await state.update_data(deposit_amount=amount)
    await state.set_state(CalcStates.deposit_rate)
    await message.answer("Введите годовую процентную ставку, %:")


@router.message(CalcStates.deposit_rate)
async def process_deposit_rate(message: Message, state: FSMContext) -> None:
    try:
        rate = parse_number(message.text or "", "процентная ставка", allow_zero=True)
    except FinanceInputError as exc:
        await message.answer(f"{exc} Повторите ввод:")
        return

    await state.update_data(deposit_rate=rate)
    await state.set_state(CalcStates.deposit_months)
    await message.answer("Введите срок вклада в месяцах:")


@router.message(CalcStates.deposit_months)
async def process_deposit_months(message: Message, state: FSMContext) -> None:
    try:
        months_raw = parse_number(message.text or "", "срок в месяцах")
        months = int(months_raw)
        if months != months_raw or months <= 0:
            raise FinanceInputError("Срок должен быть целым положительным числом.")
    except FinanceInputError as exc:
        await message.answer(f"{exc} Повторите ввод:")
        return

    await state.update_data(deposit_months=months)
    await state.set_state(CalcStates.deposit_topup)
    await message.answer("Введите ежемесячное пополнение (0, если без пополнений):")


@router.message(CalcStates.deposit_topup)
async def process_deposit_topup(message: Message, state: FSMContext, db_path: str) -> None:
    try:
        topup = parse_number(message.text or "", "ежемесячное пополнение", allow_zero=True)
        data = await state.get_data()
        res = calc_deposit(
            principal=data["deposit_amount"],
            annual_rate=data["deposit_rate"],
            months=data["deposit_months"],
            monthly_topup=topup,
            capitalization=True,
        )
    except FinanceInputError as exc:
        await message.answer(f"{exc} Повторите ввод:")
        return

    user_id = message.from_user.id if message.from_user else 0
    settings = get_user_settings(db_path, user_id)
    dec = settings["decimals"]
    cur = settings["currency"]

    await state.clear()
    await message.answer(
        f"Вклад ({data['deposit_months']} мес., с капитализацией):\n"
        f"• Вложено: {fmt_money(res.total_deposited, dec)} {cur}\n"
        f"• Проценты: {fmt_money(res.interest_earned, dec)} {cur}\n"
        f"• Итоговая сумма: {fmt_money(res.final_amount, dec)} {cur}",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("rate"))
@router.message(F.text == "Курс валют")
async def start_convert(message: Message, state: FSMContext, db_path: str) -> None:
    user_id = message.from_user.id if message.from_user else 0
    settings = get_user_settings(db_path, user_id)
    await state.set_state(CalcStates.convert_amount_state)
    await message.answer(
        f"Базовая валюта: {settings['currency']}. Введите сумму для конвертации:"
    )


@router.message(CalcStates.convert_amount_state)
async def process_convert_amount(message: Message, state: FSMContext) -> None:
    try:
        amount = parse_number(message.text or "", "сумма")
    except FinanceInputError as exc:
        await message.answer(f"{exc} Повторите ввод:")
        return

    await state.update_data(convert_amount=amount)
    await state.set_state(CalcStates.convert_target)
    await message.answer("Введите код валюты назначения (например, USD, EUR, PLN):")


@router.message(CalcStates.convert_target)
async def process_convert_target(
    message: Message,
    state: FSMContext,
    db_path: str,
    rates_api_url: str,
) -> None:
    target = (message.text or "").strip().upper()
    if len(target) != 3 or not target.isalpha():
        await message.answer("Введите 3 латинские буквы кода валюты (например, USD):")
        return

    user_id = message.from_user.id if message.from_user else 0
    settings = get_user_settings(db_path, user_id)
    base = settings["currency"]
    dec = settings["decimals"]
    data = await state.get_data()
    amount = data["convert_amount"]

    try:
        url_template = (
            rates_api_url
            if "{base}" in rates_api_url
            else f"https://open.er-api.com/v6/latest/{base}"
        )
        rates = await fetch_rates(base_currency=base, api_url_template=url_template)
        converted = convert_amount(
            amount=amount,
            from_currency=base,
            to_currency=target,
            rates_from_base=rates,
            base_currency=base,
        )
    except RatesApiError as exc:
        await state.clear()
        await message.answer(f"Ошибка при получении курса: {exc}", reply_markup=main_menu_keyboard())
        return

    await state.clear()
    await message.answer(
        f"{fmt_money(amount, dec)} {base} = {fmt_money(converted, dec)} {target}",
        reply_markup=main_menu_keyboard(),
    )


@router.message(Command("settings"))
@router.message(F.text == "Настройки")
async def start_settings(message: Message, state: FSMContext, db_path: str) -> None:
    user_id = message.from_user.id if message.from_user else 0
    settings = get_user_settings(db_path, user_id)
    await state.set_state(CalcStates.settings_field)
    await message.answer(
        "Настройки пользователя:\n"
        f"• Валюта: {settings['currency']}\n"
        f"• Знаков после запятой: {settings['decimals']}\n"
        f"• Ставка по умолчанию: {settings['rate']}%\n\n"
        "Выберите параметр для изменения:",
        reply_markup=settings_keyboard(),
    )


@router.message(CalcStates.settings_field, F.text == "Назад")
async def settings_back(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Главное меню:", reply_markup=main_menu_keyboard())


@router.message(CalcStates.settings_field)
async def choose_settings_field(message: Message, state: FSMContext) -> None:
    choice = (message.text or "").strip()
    mapping = {
        "Валюта": ("currency", "Введите новый код валюты (3 буквы, например USD или RUB):"),
        "Знаки после запятой": (
            "decimals",
            "Введите количество знаков после запятой (целое число от 0 до 8):",
        ),
        "Ставка по умолчанию": (
            "rate",
            "Введите процентную ставку по умолчанию (например, 15.0):",
        ),
    }
    if choice not in mapping:
        await message.answer("Выберите пункт на клавиатуре или нажмите «Назад».")
        return

    field_key, prompt = mapping[choice]
    await state.update_data(settings_key=field_key)
    await state.set_state(CalcStates.settings_value)
    await message.answer(prompt, reply_markup=main_menu_keyboard())


@router.message(CalcStates.settings_value)
async def save_settings_value(message: Message, state: FSMContext, db_path: str) -> None:
    user_id = message.from_user.id if message.from_user else 0
    settings = get_user_settings(db_path, user_id)
    data = await state.get_data()
    key = data["settings_key"]
    raw_value = (message.text or "").strip()

    try:
        if key == "currency":
            settings["currency"] = raw_value.upper()
        elif key == "decimals":
            val = int(raw_value)
            settings["decimals"] = val
        elif key == "rate":
            settings["rate"] = parse_number(raw_value, "ставка по умолчанию", allow_zero=True)

        save_user_settings(db_path, user_id, settings)
    except (ValueError, FinanceInputError) as exc:
        await message.answer(f"Ошибка: {exc} Попробуйте ещё раз:")
        return

    await state.clear()
    await message.answer("Настройки сохранены.", reply_markup=main_menu_keyboard())


async def main() -> None:
    cfg = load_config()
    init_db(cfg["db_path"])

    bot = Bot(token=cfg["bot_token"])
    dp = Dispatcher()
    dp.include_router(router)

    await dp.start_polling(
        bot,
        db_path=cfg["db_path"],
        rates_api_url=cfg["rates_api_url"],
    )


if __name__ == "__main__":
    asyncio.run(main())