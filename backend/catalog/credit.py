from decimal import Decimal, ROUND_HALF_UP


INITIAL_UTANG_LIMIT = Decimal('20000.00')
UTANG_REPAYMENT_THRESHOLD = Decimal('0.75')
ON_TIME_LIMIT_INCREASE = Decimal('0.15')
UTANG_REPAYMENT_OPTIONS = (
    'one_month_full_payment',
    'four_weekly_installments',
)


def has_paid_required_utang(
    previous_utang: Decimal,
    amount_paid: Decimal,
) -> bool:
    if previous_utang < 0 or amount_paid < 0:
        raise ValueError('Utang balances and payments cannot be negative')
    if previous_utang <= 0:
        return True
    return amount_paid >= previous_utang * UTANG_REPAYMENT_THRESHOLD


def increased_utang_limit(
    current_limit: Decimal,
    loan_repaid_on_time: bool,
) -> Decimal:
    if current_limit < 0:
        raise ValueError('Utang limit cannot be negative')
    if not loan_repaid_on_time:
        return current_limit
    return (current_limit * (Decimal('1') + ON_TIME_LIMIT_INCREASE)).quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP,
    )


def reduced_utang_limit(current_limit: Decimal) -> Decimal:
    if current_limit < 0:
        raise ValueError('Utang limit cannot be negative')
    return (current_limit * (Decimal('1') - ON_TIME_LIMIT_INCREASE)).quantize(
        Decimal('0.01'),
        rounding=ROUND_HALF_UP,
    )
