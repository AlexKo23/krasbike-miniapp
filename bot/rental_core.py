"""Pure rental lifecycle, safe to test locally with synthetic customers.
Production integration must verify each payment directly with the merchant.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional
import re

UTC = timezone.utc

class RentalError(ValueError):
    pass

@dataclass(frozen=True)
class Tariff:
    days: int
    amount_kopecks: int
    def __post_init__(self):
        if self.days <= 0 or self.amount_kopecks <= 0:
            raise RentalError('Неверный тариф')

@dataclass(frozen=True)
class VerifiedPayment:
    order_id: str
    amount_kopecks: int
    status: str
    currency: str = '643'

@dataclass(frozen=True)
class Rental:
    customer: int
    bike: str
    paid_until: Optional[datetime] = None
    delivered: bool = False
    closed: bool = False

    def status(self, now: datetime) -> str:
        if self.closed: return 'closed'
        if self.paid_until is None: return 'awaiting_payment'
        if not self.delivered: return 'awaiting_handover'
        return 'active' if now < self.paid_until else 'overdue'

def deep_link(bike: str, username: str = 'Krasbike_bot') -> str:
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,58}', bike):
        raise RentalError('Некорректный номер велосипеда')
    if not re.fullmatch(r'[A-Za-z0-9_]{5,32}', username):
        raise RentalError('Некорректный username')
    return f'https://t.me/{username}?start=bike_{bike}'

def parse_start(text: str) -> Optional[str]:
    match = re.fullmatch(r'/start(?:@Krasbike_bot)?\s+bike_([A-Za-z0-9_-]{1,58})', text.strip(), re.I)
    return match.group(1) if match else None

def verify_payment(order_id: str, tariff: Tariff, payment: VerifiedPayment) -> None:
    if payment.order_id != order_id or payment.status != 'paid' or payment.currency != '643' or payment.amount_kopecks != tariff.amount_kopecks:
        raise RentalError('Оплата не подтверждена банком или не совпадает с заказом')

def renewal_due(paid_until: datetime, now: datetime, days: int) -> datetime:
    # Preserve unpaid time: late payment counts from existing deadline, not now.
    if paid_until.tzinfo is None or now.tzinfo is None or days <= 0:
        raise RentalError('Некорректная дата или период')
    return paid_until + timedelta(days=days)

def reminder_kind(rental: Rental, now: datetime) -> Optional[str]:
    if rental.status(now) not in ('active', 'overdue'): return None
    remaining = rental.paid_until - now
    if remaining <= timedelta(0): return 'overdue'
    if remaining <= timedelta(hours=24): return 'due_soon'
    return None
