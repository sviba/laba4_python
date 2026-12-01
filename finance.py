from __future__ import annotations

import math
from dataclasses import dataclass


class FinanceInputError(ValueError):
    # Ошибка некорректных входных данных.
    pass


@dataclass(frozen=True)
class LoanResult:
    monthly_payment: float
    total_payment: float
    overpayment: float


@dataclass(frozen=True)
class DepositResult:
    final_amount: float
    total_deposited: float
    interest_earned: float


def parse_number(raw: str, field_name: str = "значение", allow_zero: bool = False) -> float:
    cleaned = raw.strip().replace(" ", "").replace(",", ".")
    try:
        value = float(cleaned)
    except ValueError as exc:
        raise FinanceInputError(f"Поле «{field_name}» должно быть числом.") from exc

    if not math.isfinite(value):
        raise FinanceInputError(f"Поле «{field_name}» должно быть конечным числом.")
    if allow_zero and value < 0:
        raise FinanceInputError(f"Поле «{field_name}» не может быть отрицательным.")
    if not allow_zero and value <= 0:
        raise FinanceInputError(f"Поле «{field_name}» должно быть больше нуля.")
    return value


def calc_loan(principal: float, annual_rate: float, months: int) -> LoanResult:
    if principal <= 0 or annual_rate < 0 or months <= 0:
        raise FinanceInputError("Некорректные параметры кредита.")

    monthly_rate = (annual_rate / 100.0) / 12.0
    if monthly_rate == 0.0:
        monthly_payment = principal / months
    else:
        factor = (1.0 + monthly_rate) ** months
        monthly_payment = principal * (monthly_rate * factor) / (factor - 1.0)

    total_payment = monthly_payment * months
    overpayment = total_payment - principal

    return LoanResult(
        monthly_payment=round(monthly_payment, 2),
        total_payment=round(total_payment, 2),
        overpayment=round(overpayment, 2),
    )


def calc_deposit(
    principal: float,
    annual_rate: float,
    months: int,
    monthly_topup: float = 0.0,
    capitalization: bool = True,
) -> DepositResult:
    if principal < 0 or annual_rate < 0 or months <= 0 or monthly_topup < 0:
        raise FinanceInputError("Некорректные параметры вклада.")
    if principal == 0 and monthly_topup <= 0:
        raise FinanceInputError("Укажите начальную сумму или ежемесячное пополнение.")

    monthly_rate = (annual_rate / 100.0) / 12.0
    balance = principal
    accrued_interest = 0.0

    for _ in range(months):
        month_interest = balance * monthly_rate
        if capitalization:
            balance += month_interest
        else:
            accrued_interest += month_interest

        if monthly_topup > 0:
            balance += monthly_topup

    final_amount = balance if capitalization else (balance + accrued_interest)
    total_deposited = principal + monthly_topup * months
    interest_earned = final_amount - total_deposited

    return DepositResult(
        final_amount=round(final_amount, 2),
        total_deposited=round(total_deposited, 2),
        interest_earned=round(interest_earned, 2),
    )