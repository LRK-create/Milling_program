"""Look up chemicals in PubChem by CAS number.

A CAS number does not always lead to one compound in PubChem: a name search
may find nothing (Li2S, 12136-58-2) or the wrong form (P4S10 for P2S5,
1314-80-3), and the registry-number search returns several compounds, some of
them ions or hydrates. So the lookup returns every candidate and the user
picks one. Densities in PubChem are free text, so they are offered as
suggestions with their source text, for the user to confirm.

Every network call goes through a ``Fetch`` function, so tests can replace it
with recorded responses.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

BASE_URL = "https://pubchem.ncbi.nlm.nih.gov/rest"
TIMEOUT_S = 15.0
USER_AGENT = "milling-doe (https://github.com/LRK-create/Milling_program)"

Fetch = Callable[[str], tuple[int, bytes]]
"""Takes a URL, returns (HTTP status, body). Raises PubChemError if PubChem
cannot be reached."""


class PubChemError(Exception):
    """PubChem could not be reached, or answered with an error."""


@dataclass(frozen=True)
class Candidate:
    """A PubChem compound that may be the chemical the user means."""

    cid: int
    title: str
    formula: str
    molar_mass: float
    """kg/mol"""


@dataclass(frozen=True)
class DensitySuggestion:
    """A density read from PubChem's free text, with that text."""

    density: float
    """kg/m^3"""
    source_text: str


_CAS_PATTERN = re.compile(r"^(\d{2,7})-(\d{2})-(\d)$")


def is_valid_cas(cas: str) -> bool:
    """Check a CAS number's format and check digit."""
    match = _CAS_PATTERN.match(cas.strip())
    if match is None:
        return False
    digits = (match.group(1) + match.group(2))[::-1]
    total = sum((i + 1) * int(d) for i, d in enumerate(digits))
    return total % 10 == int(match.group(3))


def urllib_fetch(url: str) -> tuple[int, bytes]:
    """Fetch a URL from PubChem with the standard library."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            status: int = response.status
            body: bytes = response.read()
            return status, body
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return 404, error.read()
        raise PubChemError(f"PubChem answered with HTTP {error.code}") from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise PubChemError(f"could not reach PubChem: {error}") from error


def _get_json(url: str, fetch: Fetch) -> Any | None:
    """Return the decoded JSON, or None if PubChem found nothing."""
    status, body = fetch(url)
    if status == 404:
        return None
    if status != 200:
        raise PubChemError(f"PubChem answered with HTTP {status}")
    try:
        return json.loads(body)
    except json.JSONDecodeError as error:
        raise PubChemError("PubChem sent a response that is not JSON") from error


def _candidates(data: Any | None) -> list[Candidate]:
    if data is None:
        return []
    found = []
    for entry in data.get("PropertyTable", {}).get("Properties", []):
        try:
            found.append(
                Candidate(
                    cid=int(entry["CID"]),
                    title=str(entry.get("Title", "")),
                    formula=str(entry["MolecularFormula"]),
                    molar_mass=float(entry["MolecularWeight"]) * 1e-3,
                )
            )
        except (KeyError, ValueError):
            continue  # an entry without formula or molar mass is no use
    return found


def find_compounds(cas: str, fetch: Fetch = urllib_fetch) -> list[Candidate]:
    """Return every PubChem compound that matches this CAS number.

    The name-search hit, if any, comes first, then the registry-number hits,
    without duplicates. An empty list means PubChem knows no such compound.

    Raises
    ------
    ValueError
        If the CAS number is malformed or its check digit is wrong.
    PubChemError
        If PubChem cannot be reached.
    """
    cas = cas.strip()
    if not is_valid_cas(cas):
        raise ValueError(f"{cas!r} is not a valid CAS number")
    quoted = urllib.parse.quote(cas)
    properties = "property/Title,MolecularFormula,MolecularWeight/JSON"
    by_name = _get_json(f"{BASE_URL}/pug/compound/name/{quoted}/{properties}", fetch)
    by_number = _get_json(
        f"{BASE_URL}/pug/compound/xref/RN/{quoted}/{properties}", fetch
    )
    seen: set[int] = set()
    result = []
    for candidate in _candidates(by_name) + _candidates(by_number):
        if candidate.cid not in seen:
            seen.add(candidate.cid)
            result.append(candidate)
    return result


_LEADING_NUMBER = re.compile(r"^\s*(\d+(?:\.\d+)?)")
_ALLOWED_UNIT_TEXT = re.compile(r"g/cm|g/cu cm|g/ml|g/cc|°c|@|at |\(|$", re.I)

MIN_DENSITY = 100.0
MAX_DENSITY = 25_000.0
"""kg/m^3. A parsed number outside this range is not offered."""


def _strings(node: Any) -> list[str]:
    found: list[str] = []
    if isinstance(node, dict):
        for item in node.get("StringWithMarkup", []):
            if isinstance(item, dict) and "String" in item:
                found.append(str(item["String"]))
        for value in node.values():
            found.extend(_strings(value))
    elif isinstance(node, list):
        for value in node:
            found.extend(_strings(value))
    return found


def find_densities(cid: int, fetch: Fetch = urllib_fetch) -> list[DensitySuggestion]:
    """Return the densities PubChem lists for a compound, as suggestions.

    Only texts that start with a number are used, read as g/cm^3 (PubChem
    gives either g/cm^3 or specific gravity against water, which is the same
    number). Texts about something else, such as a melt, are skipped.
    """
    data = _get_json(
        f"{BASE_URL}/pug_view/data/compound/{cid}/JSON?heading=Density", fetch
    )
    if data is None:
        return []
    suggestions = []
    for text in _strings(data):
        if "molten" in text.lower() or "liquid" in text.lower():
            continue
        match = _LEADING_NUMBER.match(text)
        if match is None:
            continue
        rest = text[match.end() :].strip()
        if not _ALLOWED_UNIT_TEXT.match(rest):
            continue
        density = float(match.group(1)) * 1e3
        if MIN_DENSITY <= density <= MAX_DENSITY:
            suggestions.append(DensitySuggestion(density, text))
    return suggestions
