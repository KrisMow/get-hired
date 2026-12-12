"""Match a Poster's name to one company in the register, and the fixed Poster type rules.

A company matches when its legal name, full name or acronym equals the Poster's
name once case, accents, punctuation and legal forms (SAS, SARL...) are set
aside. Ceased companies never match. The register's full-text search always
offers near names too; those are candidates, never a match, so the enricher
never guesses: no equal name means not found, several equal names mean the
Candidate must choose.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any

# NAF code -> Poster type. Any other code (or none) leaves the type to Jev.
NAF_POSTER_TYPE = {
    "78.10Z": "cabinet",  # Activités des agences de placement de main-d'oeuvre
    "78.20Z": "interim",  # Activités des agences de travail temporaire
    "62.02A": "esn",      # Conseil en systèmes et logiciels informatiques (likely ESN)
}

# INSEE headcount bands (tranche_effectif_salarie) -> employees.
SIZE_BANDS = {
    "00": "0", "01": "1-2", "02": "3-5", "03": "6-9", "11": "10-19", "12": "20-49",
    "21": "50-99", "22": "100-199", "31": "200-249", "32": "250-499", "41": "500-999",
    "42": "1000-1999", "51": "2000-4999", "52": "5000-9999", "53": "10000+",
}

_LEGAL_FORMS = {"sa", "sas", "sasu", "sarl", "eurl", "sci", "snc", "scop", "selarl"}
_NAF = re.compile(r"^(\d{2})\.?(\d{2})([A-Z])$")


@dataclass(frozen=True)
class Company:
    siren: str
    name: str
    naf_code: str | None
    size: str | None
    city: str | None

    def as_dict(self) -> dict[str, str | None]:
        return {"siren": self.siren, "name": self.name, "naf_code": self.naf_code,
                "size": self.size, "city": self.city}


@dataclass(frozen=True)
class Lookup:
    matches: list[Company]     # companies whose name equals the Poster's
    candidates: list[Company]  # every active company the register offered


def lookup(poster: str, body: Any) -> Lookup:
    wanted = normalise_name(poster)
    results = body.get("results") if isinstance(body, dict) else None
    active = [
        result for result in (results or [])
        if isinstance(result, dict) and result.get("siren") and result.get("etat_administratif") != "C"
    ]
    matches = [_company(result) for result in active if wanted in _names(result)]
    return Lookup(matches, [_company(result) for result in active])


def poster_type_for(naf_code: str | None) -> str | None:
    """The Poster type the NAF code decides, or None when Jev must decide."""
    return NAF_POSTER_TYPE.get(naf_code or "")


def normalise_name(name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    words = re.sub(r"[^a-z0-9]+", " ", ascii_name.lower()).split()
    return " ".join(word for word in words if word not in _LEGAL_FORMS)


def normalise_naf(code: Any) -> str | None:
    found = _NAF.match(str(code or "").strip().upper())
    return f"{found[1]}.{found[2]}{found[3]}" if found else None


def _names(result: dict[str, Any]) -> set[str]:
    full = str(result.get("nom_complet") or "")
    raw = (result.get("nom_raison_sociale"), full, re.sub(r"\(.*?\)", "", full), result.get("sigle"))
    return {normalise_name(str(name)) for name in raw if name} - {""}


def _company(result: dict[str, Any]) -> Company:
    seat = result.get("siege") if isinstance(result.get("siege"), dict) else {}
    return Company(
        siren=str(result["siren"]),
        name=str(result.get("nom_raison_sociale") or result.get("nom_complet") or ""),
        naf_code=normalise_naf(result.get("activite_principale")),
        size=SIZE_BANDS.get(str(result.get("tranche_effectif_salarie") or "")),
        city=(seat or {}).get("libelle_commune"),
    )
