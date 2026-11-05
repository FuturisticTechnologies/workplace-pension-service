"""PAYE tax-code parsing and calculation helpers for Milestone 4."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Literal, cast

from fastapi import HTTPException, status

MONEY = Decimal("0.01")
RATE = Decimal("0.0001")
TaxBasis = Literal["cumulative", "non_cumulative"]
TAX_BASIS_CUMULATIVE: TaxBasis = "cumulative"
TAX_BASIS_NON_CUMULATIVE: TaxBasis = "non_cumulative"
PAY_FREQUENCY_PERIODS = {
    "weekly": 52,
    "fortnightly": 26,
    "four_weekly": 13,
    "monthly": 12,
}

_TAX_CODE_RE = re.compile(
    r"^(BR|D0|D1|NT|0T|K[0-9]{1,4}|[0-9]{1,4}([LMNT])?)(M1|W1|X)?$",
    re.IGNORECASE,
)
_K_CODE_RE = re.compile(r"^K([0-9]{1,4})$")
_NUMERIC_CODE_RE = re.compile(r"^([0-9]{1,4})([LMNT])?$")
_BASIS_SUFFIXES = ("M1", "W1", "X")


@dataclass(frozen=True)
class PayeReference:
    tax_year: int
    personal_allowance: Decimal
    basic_rate_limit: Decimal
    higher_rate_limit: Decimal
    basic_rate: Decimal
    higher_rate: Decimal
    additional_rate: Decimal
    emergency_tax_code: str
    source: str


@dataclass(frozen=True)
class TaxCodeDetails:
    tax_code: str
    base_code: str
    tax_basis: TaxBasis
    annual_allowance: Decimal
    flat_rate: Decimal | None
    no_tax: bool
    is_k_code: bool


@dataclass(frozen=True)
class PayeCalculation:
    tax_code: str
    tax_basis: TaxBasis
    taxable_pay: Decimal
    taxable_pay_to_date: Decimal
    tax_allowance: Decimal
    tax_due_to_date: Decimal
    tax_paid_to_date: Decimal
    paye_tax: Decimal
    cap_applied: bool
    is_k_code: bool
    reference: PayeReference


PAYE_TAX_YEAR_REFERENCES = [
    {
        "tax_year": 2026,
        "region": "uk",
        "personal_allowance": Decimal("12570.00"),
        "basic_rate_limit": Decimal("37700.00"),
        "higher_rate_limit": Decimal("125140.00"),
        "basic_rate": Decimal("0.2000"),
        "higher_rate": Decimal("0.4000"),
        "additional_rate": Decimal("0.4500"),
        "emergency_tax_code": "1257L",
        "effective_from": "2026-04-06",
        "effective_to": "2027-04-05",
        "source": "GOV.UK 2026 to 2027 Income Tax and PAYE tax-code guidance",
    }
]

TAX_CODE_TREATMENTS = [
    {
        "code": "####L",
        "label": "Standard allowance",
        "description": "Numeric allowance code, cumulative unless M1/W1/X is present.",
    },
    {
        "code": "BR",
        "label": "Basic rate",
        "description": "All taxable pay deducted at 20%.",
    },
    {
        "code": "D0",
        "label": "Higher rate",
        "description": "All taxable pay deducted at 40%.",
    },
    {
        "code": "D1",
        "label": "Additional rate",
        "description": "All taxable pay deducted at 45%.",
    },
    {
        "code": "NT",
        "label": "No tax",
        "description": "No PAYE is deducted.",
    },
    {
        "code": "0T",
        "label": "No allowance",
        "description": "Taxable pay is banded from the first pound.",
    },
    {
        "code": "K####",
        "label": "Negative allowance",
        "description": "Adds a notional taxable adjustment and applies the 50% PAYE cap.",
    },
    {
        "code": "M1/W1/X",
        "label": "Non-cumulative basis",
        "description": "Calculates PAYE using only the current pay period.",
    },
]


def money(value: Decimal) -> Decimal:
    return value.quantize(MONEY, rounding=ROUND_HALF_UP)


def rate(value: Decimal) -> Decimal:
    return value.quantize(RATE, rounding=ROUND_HALF_UP)


def normalize_tax_code(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError("Tax code must be a string")
    cleaned = value.strip().upper().replace(" ", "").replace("/", "")
    if not _TAX_CODE_RE.fullmatch(cleaned):
        raise ValueError("Invalid UK tax code")
    return cleaned


def parse_tax_code(value: str, tax_basis: TaxBasis | None = None) -> TaxCodeDetails:
    tax_code = normalize_tax_code(value)
    base_code = tax_code
    inferred_basis: TaxBasis = TAX_BASIS_CUMULATIVE
    for suffix in _BASIS_SUFFIXES:
        if base_code.endswith(suffix):
            base_code = base_code.removesuffix(suffix)
            inferred_basis = TAX_BASIS_NON_CUMULATIVE
            break

    flat_rates = {
        "BR": Decimal("0.2000"),
        "D0": Decimal("0.4000"),
        "D1": Decimal("0.4500"),
    }
    if base_code == "NT":
        return TaxCodeDetails(
            tax_code=tax_code,
            base_code=base_code,
            tax_basis=tax_basis or TAX_BASIS_NON_CUMULATIVE,
            annual_allowance=Decimal("0.00"),
            flat_rate=None,
            no_tax=True,
            is_k_code=False,
        )
    if base_code in flat_rates:
        return TaxCodeDetails(
            tax_code=tax_code,
            base_code=base_code,
            tax_basis=tax_basis or TAX_BASIS_NON_CUMULATIVE,
            annual_allowance=Decimal("0.00"),
            flat_rate=flat_rates[base_code],
            no_tax=False,
            is_k_code=False,
        )
    if base_code == "0T":
        return TaxCodeDetails(
            tax_code=tax_code,
            base_code=base_code,
            tax_basis=tax_basis or inferred_basis,
            annual_allowance=Decimal("0.00"),
            flat_rate=None,
            no_tax=False,
            is_k_code=False,
        )

    k_match = _K_CODE_RE.fullmatch(base_code)
    if k_match:
        negative_allowance = Decimal((int(k_match.group(1)) + 1) * 10)
        return TaxCodeDetails(
            tax_code=tax_code,
            base_code=base_code,
            tax_basis=tax_basis or inferred_basis,
            annual_allowance=-negative_allowance,
            flat_rate=None,
            no_tax=False,
            is_k_code=True,
        )

    numeric_match = _NUMERIC_CODE_RE.fullmatch(base_code)
    if numeric_match:
        allowance = Decimal(int(numeric_match.group(1)) * 10)
        return TaxCodeDetails(
            tax_code=tax_code,
            base_code=base_code,
            tax_basis=tax_basis or inferred_basis,
            annual_allowance=allowance,
            flat_rate=None,
            no_tax=False,
            is_k_code=False,
        )

    raise ValueError("Invalid UK tax code")


def infer_tax_basis(value: str) -> TaxBasis:
    return parse_tax_code(value).tax_basis


def periods_per_year(pay_frequency: str) -> Decimal:
    periods = PAY_FREQUENCY_PERIODS.get(pay_frequency)
    if periods is not None:
        return Decimal(str(periods))
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Unsupported pay frequency",
    )


def default_paye_reference(tax_year: int) -> PayeReference:
    current = cast(dict[str, Any], PAYE_TAX_YEAR_REFERENCES[0])
    return PayeReference(
        tax_year=tax_year,
        personal_allowance=current["personal_allowance"],
        basic_rate_limit=current["basic_rate_limit"],
        higher_rate_limit=current["higher_rate_limit"],
        basic_rate=current["basic_rate"],
        higher_rate=current["higher_rate"],
        additional_rate=current["additional_rate"],
        emergency_tax_code=current["emergency_tax_code"],
        source=current["source"],
    )


def calculate_paye(
    *,
    gross_pay: Decimal,
    taxable_pay: Decimal,
    tax_code: str,
    tax_basis: TaxBasis | None,
    pay_frequency: str,
    period_number: int,
    previous_taxable_pay_ytd: Decimal,
    previous_paye_tax_ytd: Decimal,
    reference: PayeReference,
) -> PayeCalculation:
    details = parse_tax_code(tax_code, tax_basis)
    periods = periods_per_year(pay_frequency)

    if details.no_tax:
        return PayeCalculation(
            tax_code=details.tax_code,
            tax_basis=details.tax_basis,
            taxable_pay=money(taxable_pay),
            taxable_pay_to_date=money(previous_taxable_pay_ytd + taxable_pay),
            tax_allowance=Decimal("0.00"),
            tax_due_to_date=money(previous_paye_tax_ytd),
            tax_paid_to_date=money(previous_paye_tax_ytd),
            paye_tax=Decimal("0.00"),
            cap_applied=False,
            is_k_code=False,
            reference=reference,
        )

    if details.flat_rate is not None:
        raw_tax = money(taxable_pay * details.flat_rate)
        tax = _apply_deduction_cap(raw_tax, gross_pay)
        return PayeCalculation(
            tax_code=details.tax_code,
            tax_basis=details.tax_basis,
            taxable_pay=money(taxable_pay),
            taxable_pay_to_date=money(previous_taxable_pay_ytd + taxable_pay),
            tax_allowance=Decimal("0.00"),
            tax_due_to_date=money(previous_paye_tax_ytd + tax),
            tax_paid_to_date=money(previous_paye_tax_ytd),
            paye_tax=tax,
            cap_applied=tax < raw_tax,
            is_k_code=False,
            reference=reference,
        )

    if details.tax_basis == TAX_BASIS_CUMULATIVE:
        period_factor = Decimal(period_number) / periods
        taxable_to_date = money(previous_taxable_pay_ytd + taxable_pay)
        allowance = money(details.annual_allowance * period_factor)
        basic_limit = money(reference.basic_rate_limit * period_factor)
        higher_limit = money(reference.higher_rate_limit * period_factor)
        taxable_after_allowance = _taxable_after_allowance(taxable_to_date, allowance)
        tax_due_to_date = _banded_tax(
            taxable_after_allowance,
            basic_limit,
            higher_limit,
            reference,
        )
        raw_tax = money(max(Decimal("0.00"), tax_due_to_date - previous_paye_tax_ytd))
    else:
        taxable_to_date = money(previous_taxable_pay_ytd + taxable_pay)
        allowance = money(details.annual_allowance / periods)
        basic_limit = money(reference.basic_rate_limit / periods)
        higher_limit = money(reference.higher_rate_limit / periods)
        taxable_after_allowance = _taxable_after_allowance(taxable_pay, allowance)
        raw_tax = _banded_tax(
            taxable_after_allowance,
            basic_limit,
            higher_limit,
            reference,
        )
        tax_due_to_date = money(previous_paye_tax_ytd + raw_tax)

    tax = _apply_deduction_cap(raw_tax, gross_pay)
    return PayeCalculation(
        tax_code=details.tax_code,
        tax_basis=details.tax_basis,
        taxable_pay=money(taxable_pay),
        taxable_pay_to_date=taxable_to_date,
        tax_allowance=allowance,
        tax_due_to_date=money(previous_paye_tax_ytd + tax)
        if tax < raw_tax
        else tax_due_to_date,
        tax_paid_to_date=money(previous_paye_tax_ytd),
        paye_tax=tax,
        cap_applied=tax < raw_tax,
        is_k_code=details.is_k_code,
        reference=reference,
    )


def _taxable_after_allowance(taxable_pay: Decimal, allowance: Decimal) -> Decimal:
    if allowance >= Decimal("0.00"):
        return money(max(Decimal("0.00"), taxable_pay - allowance))
    return money(taxable_pay + abs(allowance))


def _banded_tax(
    taxable_after_allowance: Decimal,
    basic_limit: Decimal,
    higher_limit: Decimal,
    reference: PayeReference,
) -> Decimal:
    remaining = money(max(Decimal("0.00"), taxable_after_allowance))
    tax = Decimal("0.00")

    basic_slice = min(remaining, basic_limit)
    tax += basic_slice * reference.basic_rate
    remaining -= basic_slice

    if remaining > Decimal("0.00"):
        higher_slice_limit = max(Decimal("0.00"), higher_limit - basic_limit)
        higher_slice = min(remaining, higher_slice_limit)
        tax += higher_slice * reference.higher_rate
        remaining -= higher_slice

    if remaining > Decimal("0.00"):
        tax += remaining * reference.additional_rate

    return money(tax)


def _apply_deduction_cap(tax: Decimal, gross_pay: Decimal) -> Decimal:
    cap = money(gross_pay * Decimal("0.50"))
    return money(min(tax, cap))
