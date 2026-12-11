"""Tests for the PubChem lookup, on recorded responses."""

import pytest

from milling_doe.pubchem import (
    Fetch,
    PubChemError,
    find_compounds,
    find_densities,
    is_valid_cas,
)


@pytest.mark.parametrize(
    "cas", ["7647-14-5", "12136-58-2", "1314-80-3", "7732-18-5", " 50-00-0 "]
)
def test_valid_cas_numbers(cas: str) -> None:
    assert is_valid_cas(cas)


@pytest.mark.parametrize(
    "cas", ["7647-14-4", "12136-58-3", "1314803", "1-00-0", "abc", "", "7647-1-5"]
)
def test_invalid_cas_numbers(cas: str) -> None:
    assert not is_valid_cas(cas)


def test_invalid_cas_is_rejected_before_any_lookup() -> None:
    def no_network(url: str) -> tuple[int, bytes]:
        raise AssertionError("looked up an invalid CAS number")

    with pytest.raises(ValueError, match="not a valid CAS"):
        find_compounds("7647-14-4", no_network)


def test_li2s_found_only_by_registry_number(fetch: Fetch) -> None:
    # The name search finds nothing; the registry-number search finds four
    # compounds, and only one of them is Li2S.
    candidates = find_compounds("12136-58-2", fetch)
    assert [c.formula for c in candidates] == ["HLi2S+", "Li2S", "HLi2S+", "H2Li2S"]
    li2s = candidates[1]
    assert li2s.cid == 10290727
    assert li2s.molar_mass == pytest.approx(0.0460)


def test_p2s5_name_hit_first_without_duplicates(fetch: Fetch) -> None:
    # The name search returns the dimer P4S10; P2S5 itself is among the
    # registry-number hits. CID 14817 appears in both and is listed once.
    candidates = find_compounds("1314-80-3", fetch)
    assert candidates[0].formula == "P4S10"
    assert [c.cid for c in candidates].count(14817) == 1
    assert "P2S5" in [c.formula for c in candidates]


def test_unknown_cas_gives_no_candidates(fetch: Fetch) -> None:
    assert find_compounds("50-00-0", fetch) == []


def test_unreachable_pubchem_raises() -> None:
    def offline(url: str) -> tuple[int, bytes]:
        raise PubChemError("could not reach PubChem")

    with pytest.raises(PubChemError):
        find_compounds("7647-14-5", offline)


def test_server_error_raises() -> None:
    with pytest.raises(PubChemError, match="HTTP 503"):
        find_compounds("7647-14-5", lambda url: (503, b""))


def test_densities_from_free_text(fetch: Fetch) -> None:
    # Na2S: four texts, all usable, read as g/cm^3.
    suggestions = find_densities(14804, fetch)
    assert [s.density for s in suggestions] == [1856.0, 1856.0, 1860.0, 1856.0]
    assert suggestions[2].source_text == "1.86 g/cm³"


def test_density_of_a_melt_is_skipped(fetch: Fetch) -> None:
    # NaCl: the second text starts with an enthalpy and mentions the melt.
    suggestions = find_densities(5234, fetch)
    assert [s.density for s in suggestions] == [2170.0]


def test_no_density_in_pubchem(fetch: Fetch) -> None:
    assert find_densities(10290727, fetch) == []
