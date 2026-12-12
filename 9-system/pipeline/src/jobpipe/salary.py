"""What a Posting pays: the pay as the ad states it, and an estimated monthly net.

Sources state pay in many shapes: France Travail's "Horaire de 12.31 Euros à
13.33 Euros", "45 - 50 k€ brut annuel", "De 25 200 € à 31 000 € par an",
"2 000 € net / mois". find_salary() reads the first one it trusts and brings it
to one unit the Candidate can compare: euros net per month.

The estimate, in this order:
- per hour → per month: × the weekly hours the ad states (35 h when it states
  none) × 52 / 12, so 35 h is 151.67 h a month; per year → per month: / 12;
- Intérim: × 1.21, the 10 % end-of-mission bonus (IFM) then the 10 % paid-leave
  pay (ICCP) every temp worker receives on top of the hourly rate;
- gross → net: − 25 % for a cadre post, − 22 % otherwise (private sector, before
  income tax). An amount the ad says is net is kept as it is.
- per day (a freelance TJM, "400 € par jour"): what a service micro-entreprise
  takes home, × 16 billable days a month, − 28 % charges (2026 BNC rates: URSSAF
  contributions, CFP, and the versement libératoire as the income tax). The day
  rate stays in the display: "≈ 4 610 € net/mois (TJM 400 €/jour)".
The result is rounded to 10 €, and `basis` says how it was reached.

Pay with no amount ("A négocier", "selon profil") keeps its words in `stated`
with no figures. Amounts on a line about a bonus, meal vouchers or a company's
capital are never read as pay. Outside a "Salaire :" label (at the start of a line
or inside one, "… - Salaire : à partir de 2256€ brut"), an amount counts only when
it names its period (per hour, day, month or year) or is written in k€.

Sources' own pay fields get some slack free text does not:
- a unit that contradicts the amount is corrected to the nearest one that fits
  ("Mensuel de 32000.0 Euros" → per year, "12,51 € par an" → per hour);
- a monthly amount may be as low as 300 € (apprenticeship, part time), also for
  any `alternance` Posting; elsewhere 700 €, so a bonus is not read as pay.
Two units at once ("Mensuel de 2263.8 Euros - 15.4 € par heure") read the first.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any

HOURS_PER_WEEK = 35.0
WEEKS_PER_MONTH = 52 / 12
INTERIM_UPLIFT = 1.10 * 1.10  # IFM, then ICCP on the pay plus IFM
NET_SHARE = {True: 0.75, False: 0.78}  # cadre, non-cadre

# A day rate (TJM) as a service micro-entreprise's monthly net. The category is a
# non-regulated liberal profession (BNC, outside the Cipav), the usual one for IT,
# automation and creative freelancing; BIC services (21.2 % + CFP 0.1-0.3 % + 1.7 %)
# is for artisans and commercial services. Rates checked 2026-12-04 on
# service-public.gouv.fr (urssaf.fr refused the connection); the BNC rate rises
# year by year (24.6 % in 2025), so check it each January.
MICRO_BNC_SOCIAL_RATE = 0.256  # 2026: entreprendre.service-public.gouv.fr/vosdroits/F36232
MICRO_BNC_CFP_RATE = 0.002  # 2026, liberal profession: .../vosdroits/F23459
MICRO_BNC_INCOME_TAX_RATE = 0.022  # 2026 versement libératoire, BNC: .../vosdroits/F23267
MICRO_CHARGE_SHARE = MICRO_BNC_SOCIAL_RATE + MICRO_BNC_CFP_RATE + MICRO_BNC_INCOME_TAX_RATE
# 218 days a year (a salaried forfait-jours year: weekends, public holidays and five
# weeks off already out) less about a month (26 days) between missions = 192 = 16 × 12.
BILLABLE_DAYS_PER_MONTH = 16

_HOUR, _DAY, _MONTH, _YEAR = "hour", "day", "month", "year"
_PER = {_HOUR: "€/h", _DAY: "€/jour", _MONTH: "€/mois", _YEAR: "€/an"}

# The plausible range of one amount per period, once k€ is multiplied out.
_PLAUSIBLE = {_HOUR: (8, 300), _DAY: (50, 3_000), _MONTH: (700, 30_000), _YEAR: (8_000, 500_000)}
LOW_MONTHLY_FLOOR = 300  # an apprentice's or a part-timer's monthly pay
# The period an implausible amount is read in instead, nearest first.
_CORRECTION = {_MONTH: (_YEAR,), _YEAR: (_MONTH, _HOUR)}
_UNIT_WORD = {_HOUR: "horaire", _DAY: "journalier", _MONTH: "mensuel", _YEAR: "annuel"}

_NUMBER = r"\d{1,3}(?:[ \u00a0\u202f.]\d{3})+(?:,\d+)?|\d{1,3}(?:,\d{3})+(?!\d)|\d+(?:[.,]\d+)?"
_CURRENCY = r"(?:€|euros?\b|eur\b)"


def _amount(name: str) -> str:
    return (rf"(?P<{name}p>€\s*)?(?P<{name}>{_NUMBER})\s*(?P<{name}k>[kK](?![a-zA-Z]))?"
            rf"\s*(?P<{name}c>{_CURRENCY})?")


_PAY = re.compile(
    _amount("low") + r"(?:\s*(?:-|–|à|to)\s*" + _amount("high") + ")?",
    re.IGNORECASE,
)
_LABEL = re.compile(r"^\s*(?:salaire|rémunération|remuneration|salary|pay|package)\b\s*:?",
                    re.IGNORECASE)
_INNER_LABEL = re.compile(r"\b(?:salaire|rémunération|remuneration|salary)\s*:", re.IGNORECASE)
_PERIOD = (
    (_HOUR, re.compile(r"heure|horaire|hour|/\s*h\b|€\s*/?\s*h\b|\bbrut\s*/\s*h\b",
                       re.IGNORECASE)),
    (_DAY, re.compile(r"\bjour\b|journalier|/\s*j\b|€\s*/?\s*j\b|\bTJM\b|\bday\b|daily",
                      re.IGNORECASE)),
    (_MONTH, re.compile(r"\bmois\b|mensuel|month", re.IGNORECASE)),
    (_YEAR, re.compile(r"\ban\b|annuel|année|year|annual|\bp\.?a\b|k€", re.IGNORECASE)),
)
_NET = re.compile(r"\bnet\b", re.IGNORECASE)
_NOT_PAY = re.compile(
    r"prime|ticket|titres?[- ]restaurant|panier|indemnit|chèque|remboursement|participation"
    r"|intéressement|mutuelle|bonus|budget|chiffre d'affaires|\bca\b|capital|levée|fonds"
    r"|loyer|frais",
    re.IGNORECASE,
)
_NO_AMOUNT = re.compile(
    r"négocier|negocier|selon (?:profil|expérience|experience|compétences|competences)"
    r"|à définir|attracti|motivant|competitive|négociable|negotiable",
    re.IGNORECASE,
)
_WEEKLY_HOURS = re.compile(r"\b(\d{2})\s*h(?:eures?)?(?:\d{2})?\s*(?:/|par)\s*semaine",
                           re.IGNORECASE)
_CADRE = re.compile(
    r"qualification\s*:\s*cadre\b|statut\s*:?\s*cadre\b|\bposte (?:de )?cadre\b"
    r"|\bcadre au forfait|\bforfait jours?\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Salary:
    stated: str
    net_min: int | None = None
    net_max: int | None = None
    basis: str | None = None
    interim: bool = False
    minimum: bool = False
    day_rate: str | None = None  # "400–550" (€ a day), the TJM the estimate is from

    @property
    def display(self) -> str:
        """One line the Candidate reads in every Posting, whatever the source wrote."""
        if self.net_min is None and self.net_max is None:
            return "à négocier"
        if self.minimum:
            figure = f"dès {_euros(self.net_min)} € net/mois"
        elif self.net_max is None or self.net_max == self.net_min:
            figure = f"≈ {_euros(self.net_min)} € net/mois"
        elif self.net_min is None:
            figure = f"jusqu'à {_euros(self.net_max)} € net/mois"
        else:
            figure = f"≈ {_euros(self.net_min)}–{_euros(self.net_max)} € net/mois"
        if self.day_rate:
            figure += f" (TJM {self.day_rate} €/jour)"
        return figure + (" (IFM+ICCP inclus)" if self.interim else "")

    def fields(self) -> dict[str, Any]:
        """The Posting's salary properties."""
        return {"salary": self.display, "salary_net_min": self.net_min,
                "salary_net_max": self.net_max, "salary_stated": self.stated,
                "salary_basis": self.basis}


SALARY_FIELDS = ("salary", "salary_net_min", "salary_net_max", "salary_stated", "salary_basis")
NO_SALARY: dict[str, Any] = dict.fromkeys(SALARY_FIELDS)


def salary_fields(salary: Salary | None) -> dict[str, Any]:
    return salary.fields() if salary else dict(NO_SALARY)


def find_salary(text: str, contract: str, stated: str | None = None) -> Salary | None:
    """The pay the ad states, with its monthly net estimate; None when it states none.
    `stated` is the pay a source gives in a field of its own, read before the text."""
    lines = [line for line in (stated or "", *text.splitlines()) if line.strip()]
    labelled = [label for line in lines if (label := _labelled(line)) is not None]
    if stated and stated.strip():
        labelled.insert(0, stated)
    cadre, interim, hours = bool(_CADRE.search(text)), contract == "interim", _weekly_hours(text)
    alternance = contract == "alternance"
    for line, is_labelled in [*((line, True) for line in labelled),
                              *((line, False) for line in lines)]:
        found = _read(line, labelled=is_labelled, low_pay=is_labelled or alternance,
                      cadre=cadre, interim=interim, hours=hours)
        if found:
            return found
    for line in labelled:
        if _NO_AMOUNT.search(line):
            return Salary(stated=_tidy(line))
    return None


def _labelled(line: str) -> str | None:
    """What follows a "Salaire :" label, at the start of the line or inside it."""
    if _LABEL.match(line):
        return _LABEL.sub("", line)
    inner = _INNER_LABEL.search(line)
    return line[inner.end():] if inner else None


def _read(line: str, *, labelled: bool, low_pay: bool, cadre: bool, interim: bool,
          hours: float) -> Salary | None:
    for match in _PAY.finditer(line):
        before = line[max(0, match.start() - 30):match.start()]
        after = line[match.end():match.end() + 40]
        if _NOT_PAY.search(before):
            continue
        thousands = bool(match["lowk"] or match["highk"])
        has_currency = any(match[g] for g in ("lowc", "highc", "lowp", "highp"))
        if not labelled and not (has_currency or thousands):
            continue
        low = _number(match["low"]) * (1000 if thousands else 1)
        high = _number(match["high"]) * (1000 if thousands else 1) if match["high"] else None
        if high is not None and high < low:
            # Two units of one pay ("Mensuel de 2263.8 Euros - 15.4 € par heure"):
            # the first amount, in the unit stated before it.
            high, after = None, ""
        period = _period(before, after, thousands, low, labelled)
        if period is None:
            continue
        stated_period = period
        if not _plausible(period, low, high, low_pay):
            period = _corrected(period, low, high, low_pay) if labelled else None
            if period is None:
                continue
        net = bool(_NET.search(before + after))
        salary = _estimate(_tidy(line), low, high, period, net=net, cadre=cadre,
                           interim=interim, hours=hours, minimum_only=_from(before))
        if period != stated_period:
            first, *rest = (salary.basis or "").split(", ")
            note = f"unité corrigée : l'annonce dit {_UNIT_WORD[stated_period]}"
            salary = replace(salary, basis=", ".join([f"{first} ({note})", *rest]))
        return salary
    return None


def _period(before: str, after: str, thousands: bool, amount: float,
            labelled: bool) -> str | None:
    if thousands:
        return _YEAR
    for window, nearest in ((after, min), (before, max)):
        found = [(match.start(), period) for period, pattern in _PERIOD
                 for match in pattern.finditer(window)]
        if found:
            return nearest(found, key=lambda spot: spot[0])[1]
    if not labelled:
        return None
    for period in (_HOUR, _MONTH, _YEAR):  # a day rate always names its period
        low, high = _PLAUSIBLE[period]
        if low <= amount <= high:
            return period
    return None


def _plausible(period: str, low: float, high: float | None, low_pay: bool) -> bool:
    floor, ceiling = _PLAUSIBLE[period]
    if period == _MONTH and low_pay:
        floor = LOW_MONTHLY_FLOOR
    return all(floor <= value <= ceiling for value in (low, high) if value is not None)


def _corrected(period: str, low: float, high: float | None, low_pay: bool) -> str | None:
    """The nearest period the amount fits, when the stated one does not."""
    return next((other for other in _CORRECTION.get(period, ())
                 if _plausible(other, low, high, low_pay)), None)


def _estimate(stated: str, low: float, high: float | None, period: str, *, net: bool,
              cadre: bool, interim: bool, hours: float, minimum_only: bool) -> Salary:
    if high == low:
        high = None
    if period == _DAY:
        return _day_rate(stated, low, high, minimum_only)
    steps = [f"{_range(low, high)} {_PER[period]} {'net' if net else 'brut'}"]
    factor = 1.0
    if period == _HOUR:
        monthly_hours = hours * WEEKS_PER_MONTH
        factor *= monthly_hours
        steps.append(f"× {_decimal(monthly_hours)} h/mois ({_decimal(hours)} h/semaine)")
    elif period == _YEAR:
        factor /= 12
        steps.append("÷ 12 mois")
    if interim:
        factor *= INTERIM_UPLIFT
        steps.append("+ 21 % IFM+ICCP (intérim)")
    if not net:
        factor *= NET_SHARE[cadre]
        steps.append(f"− {100 - round(NET_SHARE[cadre] * 100)} % cotisations "
                     f"({'cadre' if cadre else 'non-cadre'})")
    net_min = _round(low * factor)
    net_max = _round(high * factor) if high is not None else None
    return Salary(stated=stated, net_min=net_min, net_max=net_max,
                  basis=", ".join(steps), interim=interim, minimum=minimum_only)


def _day_rate(stated: str, low: float, high: float | None, minimum_only: bool) -> Salary:
    """A TJM as what a service micro-entreprise takes home a month."""
    factor = BILLABLE_DAYS_PER_MONTH * (1 - MICRO_CHARGE_SHARE)
    basis = (f"{_range(low, high)} {_PER[_DAY]} (TJM) × {BILLABLE_DAYS_PER_MONTH} j "
             f"facturés/mois, − {_decimal(round(MICRO_CHARGE_SHARE * 100, 1))} % charges "
             "micro-entreprise BNC (URSSAF, CFP, impôt)")
    return Salary(stated=stated, net_min=_round(low * factor),
                  net_max=_round(high * factor) if high is not None else None,
                  basis=basis, minimum=minimum_only, day_rate=_range(low, high))


def _from(before: str) -> bool:
    return bool(re.search(r"(?:[aà] partir de|dès|from|minimum|min\.?)\s*$", before,
                          re.IGNORECASE))


def _weekly_hours(text: str) -> float:
    match = _WEEKLY_HOURS.search(text)
    hours = float(match.group(1)) if match else HOURS_PER_WEEK
    return hours if 10 <= hours <= 48 else HOURS_PER_WEEK


def _number(text: str) -> float:
    digits = re.sub(r"[   ]", "", text)
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", digits):
        digits = digits.replace(".", "")
    elif re.fullmatch(r"\d{1,3}(?:,\d{3})+", digits):
        digits = digits.replace(",", "")
    return float(digits.replace(",", "."))


def _round(value: float) -> int:
    return int(round(value / 10) * 10)


def _range(low: float, high: float | None) -> str:
    return _decimal(low) if high is None else f"{_decimal(low)}–{_decimal(high)}"


def _decimal(value: float) -> str:
    if value == int(value):
        return _euros(int(value))
    return f"{value:.2f}".replace(".", ",")


def _euros(value: int | None) -> str:
    return f"{value:,}".replace(",", " ") if value is not None else ""


def _tidy(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip(" :-")
