"""National Insurance reference data and calculations for Milestone 5."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal, cast

from fastapi import HTTPException, status

from app.core.paye import money

NiCalculationBasis = Literal[
    "period",
    "director_annual",
    "director_alternative_period",
    "director_alternative_final",
]
DirectorNiMethod = Literal["annual", "alternative"]

PAY_FREQUENCY_WEEKS = {
    "weekly": Decimal("1"),
    "fortnightly": Decimal("2"),
    "four_weekly": Decimal("4"),
}
PAY_FREQUENCY_PERIODS = {
    "weekly": 52,
    "fortnightly": 26,
    "four_weekly": 13,
    "monthly": 12,
}


@dataclass(frozen=True)
class NationalInsuranceReference:
    tax_year: int
    lower_earnings_limit: Decimal
    primary_threshold: Decimal
    secondary_threshold: Decimal
    freeport_upper_secondary_threshold: Decimal
    investment_zone_upper_secondary_threshold: Decimal
    upper_secondary_threshold: Decimal
    apprentice_upper_secondary_threshold: Decimal
    veterans_upper_secondary_threshold: Decimal
    upper_earnings_limit: Decimal
    employee_main_rate: Decimal
    employee_reduced_rate: Decimal
    employee_deferred_rate: Decimal
    employee_additional_rate: Decimal
    employer_rate: Decimal
    source: str


@dataclass(frozen=True)
class NiCategoryRule:
    code: str
    label: str
    employee_rate_band: Literal["standard", "reduced", "deferred", "exempt"]
    employer_threshold: Literal[
        "secondary", "freeport", "investment_zone", "upper_secondary", "exempt"
    ]


@dataclass(frozen=True)
class NationalInsuranceCalculation:
    ni_category: str
    niable_pay: Decimal
    employee_ni: Decimal
    employer_ni: Decimal
    primary_threshold: Decimal
    secondary_threshold: Decimal
    upper_earnings_limit: Decimal
    employee_ni_due_to_date: Decimal
    employee_ni_paid_to_date: Decimal
    employer_ni_due_to_date: Decimal
    employer_ni_paid_to_date: Decimal
    calculation_basis: NiCalculationBasis
    reference: NationalInsuranceReference


NI_CATEGORY_RULES: dict[str, NiCategoryRule] = {
    "A": NiCategoryRule("A", "Standard employee", "standard", "secondary"),
    "B": NiCategoryRule("B", "Married women and widows reduced rate", "reduced", "secondary"),
    "C": NiCategoryRule("C", "Employees over State Pension age", "exempt", "secondary"),
    "D": NiCategoryRule("D", "Investment Zone deferment", "deferred", "investment_zone"),
    "E": NiCategoryRule("E", "Investment Zone reduced rate", "reduced", "investment_zone"),
    "F": NiCategoryRule("F", "Freeport standard employee", "standard", "freeport"),
    "H": NiCategoryRule("H", "Apprentice under 25", "standard", "upper_secondary"),
    "I": NiCategoryRule("I", "Freeport reduced rate", "reduced", "freeport"),
    "J": NiCategoryRule("J", "Employee can defer National Insurance", "deferred", "secondary"),
    "K": NiCategoryRule("K", "Investment Zone over State Pension age", "exempt", "investment_zone"),
    "L": NiCategoryRule("L", "Freeport deferment", "deferred", "freeport"),
    "M": NiCategoryRule("M", "Employee under 21", "standard", "upper_secondary"),
    "N": NiCategoryRule("N", "Investment Zone standard employee", "standard", "investment_zone"),
    "S": NiCategoryRule("S", "Freeport over State Pension age", "exempt", "freeport"),
    "V": NiCategoryRule("V", "Veteran in first civilian job", "standard", "upper_secondary"),
    "X": NiCategoryRule("X", "No National Insurance contributions due", "exempt", "exempt"),
    "Z": NiCategoryRule("Z", "Under 21 with deferment", "deferred", "upper_secondary"),
}

NI_CATEGORIES = [
    {"code": rule.code, "label": rule.label}
    for rule in sorted(NI_CATEGORY_RULES.values(), key=lambda item: item.code)
]
NI_CATEGORY_CODES = set(NI_CATEGORY_RULES)

NI_TAX_YEAR_REFERENCES = [
    {
        "tax_year": 2026,
        "region": "uk",
        "lower_earnings_limit": Decimal("6708.00"),
        "primary_threshold": Decimal("12570.00"),
        "secondary_threshold": Decimal("5000.00"),
        "freeport_upper_secondary_threshold": Decimal("25000.00"),
        "investment_zone_upper_secondary_threshold": Decimal("25000.00"),
        "upper_secondary_threshold": Decimal("50270.00"),
        "apprentice_upper_secondary_threshold": Decimal("50270.00"),
        "veterans_upper_secondary_threshold": Decimal("50270.00"),
        "upper_earnings_limit": Decimal("50270.00"),
        "employee_main_rate": Decimal("0.0800"),
        "employee_reduced_rate": Decimal("0.0185"),
        "employee_deferred_rate": Decimal("0.0200"),
        "employee_additional_rate": Decimal("0.0200"),
        "employer_rate": Decimal("0.1500"),
        "effective_from": "2026-04-06",
        "effective_to": "2027-04-05",
        "source": "GOV.UK 2026 to 2027 Class 1 National Insurance rates and thresholds",
    }
]


def default_ni_reference(tax_year: int) -> NationalInsuranceReference:
    current = cast(dict[str, Any], NI_TAX_YEAR_REFERENCES[0])
    return NationalInsuranceReference(
        tax_year=tax_year,
        lower_earnings_limit=current["lower_earnings_limit"],
        primary_threshold=current["primary_threshold"],
        secondary_threshold=current["secondary_threshold"],
        freeport_upper_secondary_threshold=current["freeport_upper_secondary_threshold"],
        investment_zone_upper_secondary_threshold=current[
            "investment_zone_upper_secondary_threshold"
        ],
        upper_secondary_threshold=current["upper_secondary_threshold"],
        apprentice_upper_secondary_threshold=current["apprentice_upper_secondary_threshold"],
        veterans_upper_secondary_threshold=current["veterans_upper_secondary_threshold"],
        upper_earnings_limit=current["upper_earnings_limit"],
        employee_main_rate=current["employee_main_rate"],
        employee_reduced_rate=current["employee_reduced_rate"],
        employee_deferred_rate=current["employee_deferred_rate"],
        employee_additional_rate=current["employee_additional_rate"],
        employer_rate=current["employer_rate"],
        source=current["source"],
    )


def normalize_ni_category(value: str) -> str:
    if not isinstance(value, str):
        raise TypeError("NI category must be a string")
    category = value.strip().upper()
    if category not in NI_CATEGORY_CODES:
        raise ValueError("Unsupported NI category")
    return category


def normalize_director_ni_method(value: str | None) -> DirectorNiMethod:
    if value is None:
        return "annual"
    method = value.strip().lower()
    if method not in {"annual", "alternative"}:
        raise ValueError("Unsupported director NI method")
    return method  # type: ignore[return-value]


def periods_per_year(pay_frequency: str) -> int:
    periods = PAY_FREQUENCY_PERIODS.get(pay_frequency)
    if periods is not None:
        return periods
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail="Unsupported pay frequency",
    )


def calculate_national_insurance(
    *,
    niable_pay: Decimal,
    ni_category: str,
    pay_frequency: str,
    period_number: int,
    previous_niable_pay_ytd: Decimal,
    previous_employee_ni_ytd: Decimal,
    previous_employer_ni_ytd: Decimal,
    is_director: bool,
    director_ni_method: str | None,
    reference: NationalInsuranceReference,
) -> NationalInsuranceCalculation:
    category = normalize_ni_category(ni_category)
    method = normalize_director_ni_method(director_ni_method)
    periods = periods_per_year(pay_frequency)
    use_annual_basis = is_director and (
        method == "annual" or (method == "alternative" and period_number == periods)
    )
    basis: NiCalculationBasis = "period"
    if is_director and method == "annual":
        basis = "director_annual"
    elif is_director and method == "alternative" and period_number == periods:
        basis = "director_alternative_final"
    elif is_director and method == "alternative":
        basis = "director_alternative_period"

    current_niable_pay = money(max(Decimal("0.00"), niable_pay))
    if use_annual_basis:
        earnings_for_calculation = money(previous_niable_pay_ytd + current_niable_pay)
        thresholds = _thresholds(reference, "annual")
        employee_due_to_date = _employee_ni_for_earnings(
            earnings_for_calculation,
            category,
            thresholds,
            reference,
        )
        employer_due_to_date = _employer_ni_for_earnings(
            earnings_for_calculation,
            category,
            thresholds,
            reference,
        )
        employee_ni = money(max(Decimal("0.00"), employee_due_to_date - previous_employee_ni_ytd))
        employer_ni = money(max(Decimal("0.00"), employer_due_to_date - previous_employer_ni_ytd))
    else:
        thresholds = _thresholds(reference, pay_frequency)
        employee_ni = _employee_ni_for_earnings(
            current_niable_pay,
            category,
            thresholds,
            reference,
        )
        employer_ni = _employer_ni_for_earnings(
            current_niable_pay,
            category,
            thresholds,
            reference,
        )
        employee_due_to_date = money(previous_employee_ni_ytd + employee_ni)
        employer_due_to_date = money(previous_employer_ni_ytd + employer_ni)

    return NationalInsuranceCalculation(
        ni_category=category,
        niable_pay=current_niable_pay,
        employee_ni=employee_ni,
        employer_ni=employer_ni,
        primary_threshold=thresholds["primary_threshold"],
        secondary_threshold=thresholds["secondary_threshold"],
        upper_earnings_limit=thresholds["upper_earnings_limit"],
        employee_ni_due_to_date=employee_due_to_date,
        employee_ni_paid_to_date=money(previous_employee_ni_ytd),
        employer_ni_due_to_date=employer_due_to_date,
        employer_ni_paid_to_date=money(previous_employer_ni_ytd),
        calculation_basis=basis,
        reference=reference,
    )


def _thresholds(
    reference: NationalInsuranceReference,
    pay_frequency: str,
) -> dict[str, Decimal]:
    if pay_frequency == "annual":
        return {
            "lower_earnings_limit": reference.lower_earnings_limit,
            "primary_threshold": reference.primary_threshold,
            "secondary_threshold": reference.secondary_threshold,
            "freeport_upper_secondary_threshold": reference.freeport_upper_secondary_threshold,
            "investment_zone_upper_secondary_threshold": (
                reference.investment_zone_upper_secondary_threshold
            ),
            "upper_secondary_threshold": reference.upper_secondary_threshold,
            "upper_earnings_limit": reference.upper_earnings_limit,
        }
    if pay_frequency == "monthly":
        return {
            "lower_earnings_limit": Decimal("559.00"),
            "primary_threshold": Decimal("1048.00"),
            "secondary_threshold": Decimal("417.00"),
            "freeport_upper_secondary_threshold": Decimal("2083.00"),
            "investment_zone_upper_secondary_threshold": Decimal("2083.00"),
            "upper_secondary_threshold": Decimal("4189.00"),
            "upper_earnings_limit": Decimal("4189.00"),
        }
    weeks = PAY_FREQUENCY_WEEKS.get(pay_frequency)
    if weeks is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Unsupported pay frequency",
        )
    return {
        "lower_earnings_limit": money(Decimal("129.00") * weeks),
        "primary_threshold": money(Decimal("242.00") * weeks),
        "secondary_threshold": money(Decimal("96.00") * weeks),
        "freeport_upper_secondary_threshold": money(Decimal("481.00") * weeks),
        "investment_zone_upper_secondary_threshold": money(Decimal("481.00") * weeks),
        "upper_secondary_threshold": money(Decimal("967.00") * weeks),
        "upper_earnings_limit": money(Decimal("967.00") * weeks),
    }


def _employee_ni_for_earnings(
    earnings: Decimal,
    category: str,
    thresholds: dict[str, Decimal],
    reference: NationalInsuranceReference,
) -> Decimal:
    rule = NI_CATEGORY_RULES[category]
    if rule.employee_rate_band == "exempt":
        return Decimal("0.00")

    main_rate = {
        "standard": reference.employee_main_rate,
        "reduced": reference.employee_reduced_rate,
        "deferred": reference.employee_deferred_rate,
    }[rule.employee_rate_band]
    primary_threshold = thresholds["primary_threshold"]
    upper_earnings_limit = thresholds["upper_earnings_limit"]

    main_band = min(
        max(Decimal("0.00"), earnings - primary_threshold),
        upper_earnings_limit - primary_threshold,
    )
    additional_band = max(Decimal("0.00"), earnings - upper_earnings_limit)
    return money((main_band * main_rate) + (additional_band * reference.employee_additional_rate))


def _employer_ni_for_earnings(
    earnings: Decimal,
    category: str,
    thresholds: dict[str, Decimal],
    reference: NationalInsuranceReference,
) -> Decimal:
    rule = NI_CATEGORY_RULES[category]
    if rule.employer_threshold == "exempt":
        return Decimal("0.00")

    threshold_key = {
        "secondary": "secondary_threshold",
        "freeport": "freeport_upper_secondary_threshold",
        "investment_zone": "investment_zone_upper_secondary_threshold",
        "upper_secondary": "upper_secondary_threshold",
    }[rule.employer_threshold]
    threshold = thresholds[threshold_key]
    return money(max(Decimal("0.00"), earnings - threshold) * reference.employer_rate)
