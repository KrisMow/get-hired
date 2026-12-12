"""Every source's way of stating pay becomes one estimated monthly net."""

from __future__ import annotations

import pytest

from jobpipe.salary import (
    BILLABLE_DAYS_PER_MONTH,
    MICRO_BNC_CFP_RATE,
    MICRO_BNC_INCOME_TAX_RATE,
    MICRO_BNC_SOCIAL_RATE,
    MICRO_CHARGE_SHARE,
    find_salary,
)


@pytest.mark.parametrize(("text", "net_min", "net_max"), [
    # France Travail's own salary field, per year, month and hour.
    ("Salaire : Annuel de 36000.0 Euros à 40000.0 Euros", 2340, 2600),
    ("Salaire : Mensuel de 2000.0 Euros", 1560, None),
    ("Salaire : Horaire de 13.0 Euros à 14.0 Euros", 1540, 1660),
    ("Salaire : 26K", 1690, None),
    # Free text in ad descriptions and alert emails.
    ("CDI. 28 000 - 38 000 € / an.", 1820, 2470),
    ("De 25 200 € à 31 000 € par an.", 1640, 2020),
    ("12.31 € - 13.33 € / heure", 1460, 1580),
    ("€45,000 - €55,000 a year", 2920, 3580),
    ("Package : 45-50 k€ brut annuel", 2920, 3250),
])
def test_each_way_of_stating_pay_becomes_a_monthly_net(text, net_min, net_max):
    salary = find_salary(text, "cdi")

    assert salary is not None
    assert (salary.net_min, salary.net_max) == (net_min, net_max)


def test_an_interim_hourly_rate_includes_the_end_of_mission_and_paid_leave_pay():
    salary = find_salary("Salaire : Horaire de 12.31 Euros à 13.33 Euros", "interim")

    assert (salary.net_min, salary.net_max) == (1760, 1910)
    assert salary.display == "≈ 1 760–1 910 € net/mois (IFM+ICCP inclus)"
    assert "+ 21 % IFM+ICCP (intérim)" in salary.basis
    assert salary.stated == "Horaire de 12.31 Euros à 13.33 Euros"


def test_a_cadre_post_loses_a_quarter_to_contributions():
    cadre = find_salary("Salaire : Annuel de 48000.0 Euros\nQualification : Cadre", "cdi")
    other = find_salary("Salaire : Annuel de 48000.0 Euros\nQualification : Technicien", "cdi")

    assert cadre.net_min == 3000 and "− 25 % cotisations (cadre)" in cadre.basis
    assert other.net_min == 3120 and "− 22 % cotisations (non-cadre)" in other.basis


def test_the_stated_weekly_hours_turn_an_hourly_rate_into_a_month():
    salary = find_salary("Salaire : Horaire de 13.0 Euros\nHoraires : 39H/semaine", "cdi")

    assert salary.net_min == 1710
    assert "× 169 h/mois (39 h/semaine)" in salary.basis


def test_a_net_amount_is_kept_as_it_is():
    salary = find_salary("Rémunération : 2 000 € net / mois", "cdi")

    assert salary.net_min == 2000
    assert "cotisations" not in salary.basis


def test_a_minimum_reads_from_that_amount():
    salary = find_salary("Salaire : A partir de 40 k€ brut annuel", "cdi")

    assert salary.display == "dès 2 600 € net/mois"


def test_a_source_field_is_read_before_the_text():
    salary = find_salary("Une prime de 3 000 € par an.", "cdi", stated="35 - 40 k€ brut annuel")

    assert (salary.net_min, salary.net_max) == (2280, 2600)


def test_pay_with_no_amount_keeps_its_words_and_no_figures():
    salary = find_salary("Rémunération : selon expérience et compétences.", "cdi")

    assert salary.display == "à négocier"
    assert salary.stated == "selon expérience et compétences."
    assert salary.net_min is None and salary.net_max is None


@pytest.mark.parametrize("text", [
    "Tickets restaurant 9 € par jour",
    "SAS au capital de 10 000 €",
    "13ème mois et prime de 500 € par an",
    "Expérience : 3 An(s)",
    "Une équipe de 12 personnes, 35 000 clients.",
])
def test_amounts_that_are_not_pay_are_left_alone(text):
    assert find_salary(text, "cdi") is None


@pytest.mark.parametrize(("text", "net_min", "net_max"), [
    # A day rate × 16 billable days a month, − 28 % micro-entreprise charges (BNC).
    ("Salaire : De 150 € à 250 € par jour", 1730, 2880),
    ("TJM : 450 €", 5180, None),
    ("Rémunération : 400-550 €/j", 4610, 6340),
    ("Salaire : 600 € HT / jour", 6910, None),
    ("€500 - €650 a day", 5760, 7490),
])
def test_a_day_rate_becomes_a_micro_entreprise_monthly_net(text, net_min, net_max):
    salary = find_salary(text, "freelance")

    assert salary is not None
    assert (salary.net_min, salary.net_max) == (net_min, net_max)
    assert salary.stated
    assert "€/jour" in salary.display and "net/mois" in salary.display


def test_a_day_rate_keeps_its_stated_rate_and_shows_its_steps():
    salary = find_salary("Salaire : De 150 € à 250 € par jour", "freelance")

    assert salary.stated == "De 150 € à 250 € par jour"
    assert salary.display == "≈ 1\u202f730–2\u202f880 € net/mois (TJM 150–250 €/jour)"
    assert salary.basis == ("150–250 €/jour (TJM) × 16 j facturés/mois, "
                            "− 28 % charges micro-entreprise BNC (URSSAF, CFP, impôt)")


def test_the_micro_entreprise_charge_share_adds_up_its_2026_rates():
    assert round(MICRO_CHARGE_SHARE, 3) == round(
        MICRO_BNC_SOCIAL_RATE + MICRO_BNC_CFP_RATE + MICRO_BNC_INCOME_TAX_RATE, 3) == 0.28
    assert BILLABLE_DAYS_PER_MONTH == 16


@pytest.mark.parametrize(("stated", "net_min", "net_max", "says"), [
    # A monthly label on a yearly amount, a yearly label on an hourly one.
    ("Mensuel de 32000.0 Euros à 50000.0 Euros", 2080, 3250, "mensuel"),
    ("De 12,51 € à 14,80 € par an", 1480, 1750, "annuel"),
])
def test_a_unit_that_contradicts_the_amount_is_corrected(stated, net_min, net_max, says):
    salary = find_salary("", "cdi", stated=stated)

    assert (salary.net_min, salary.net_max) == (net_min, net_max)
    assert f"unité corrigée : l'annonce dit {says}" in salary.basis


def test_an_amount_no_unit_fits_is_still_not_read():
    assert find_salary("", "cdi", stated="Mensuel de 900000.0 Euros") is None


def test_two_units_at_once_read_the_monthly_figure():
    salary = find_salary("", "cdi", stated="Mensuel de 2263.8 Euros - 15.4 € (Euros) par heure")

    assert (salary.net_min, salary.net_max) == (1770, None)
    assert "unité corrigée" not in salary.basis


@pytest.mark.parametrize(("text", "stated", "contract", "net_min", "net_max"), [
    ("", "Mensuel de 325.52 Euros", "cdi", 250, None),
    ("", "Mensuel de 550.0 Euros à 600.0 Euros", "cdi", 430, 470),
    ("", "De 504,09 € à 1867,02 € par mois", "cdi", 390, 1460),
    ("Salaire : 450 € par mois", None, "cdi", 350, None),
    ("Apprenti payé 600 € par mois.", None, "alternance", 470, None),
])
def test_low_monthly_pay_is_read_from_a_pay_field_or_an_apprenticeship(
        text, stated, contract, net_min, net_max):
    salary = find_salary(text, contract, stated=stated)

    assert (salary.net_min, salary.net_max) == (net_min, net_max)


def test_low_monthly_pay_in_free_text_is_not_read():
    assert find_salary("Vous touchez 500 € par mois en plus.", "cdi") is None


def test_a_minimum_inside_a_sentence_is_read():
    salary = find_salary("Ce que nous vous offrons - Salaire : à partir de 2256€ brut - "
                         "Tickets restaurant", "cdi")

    assert salary.minimum and salary.net_min == 1760


@pytest.mark.parametrize("text", [
    "Tickets restaurant : D'une valeur de 9€",
    "Certification financée et une prime de 300€ à l'obtention.",
    "Prime outillage : 22 € par mois",
    "Formation prise en charge dans la limite de 400€/an.",
])
@pytest.mark.parametrize("contract", ["cdi", "alternance"])
def test_small_amounts_that_are_not_pay_stay_unread(text, contract):
    assert find_salary(text, contract) is None
