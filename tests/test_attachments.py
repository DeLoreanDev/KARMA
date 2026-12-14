"""
Tests mit den Dateien aus der Rückmeldung zu Version 0.8.7.

Die Dateien sind nicht versioniert. Ohne den Ordner anhaenge/ werden die Tests
übersprungen.
"""

from pathlib import Path

import pytest

from kbart_logic import compare_frames, find_isbn_columns, load_kbart, load_purchase

FILES = Path(__file__).resolve().parent.parent / "anhaenge"

pytestmark = pytest.mark.skipif(not FILES.exists(), reason="anhaenge/ fehlt")


def test_mohr_finds_all_titles():
    """9783161566257 wird gefunden; nur die nicht gekaufte Ausgabe wartet auf Prüfung."""
    purchase = load_purchase(FILES / "MohrET_2026-12-10.xlsx")
    result = compare_frames(load_kbart(FILES / "Mohr_Global_AllTitles_Ebooks.tsv"), purchase,
                            find_isbn_columns(purchase.columns))
    assert result.missing.empty
    assert len(result.filtered) == 47
    assert "9783161566257" in result.filtered["online_identifier"].tolist()
    assert result.held_back["online_identifier"].tolist() == ["9783161531255"]

    previous = load_kbart(FILES / "Mohr_08_05_kbart_gefiltert.tsv")["online_identifier"]
    assert set(previous) - set(result.filtered["online_identifier"]) == {"9783161531255"}


@pytest.mark.parametrize("name, header, titles", [
    ("Versandliste_utb_studi-e-books_2026.xlsx", 8, 111),
    ("Versandlliste_utb_scholars_EBS_2026.xlsx", 7, 174),
])
def test_utb_lists_with_headers_below_an_intro(name, header, titles):
    """Die Titelzahl entspricht der Angabe im Vorspann der Versandliste."""
    purchase = load_purchase(FILES / name)
    assert purchase.index[0] + 1 == header
    assert find_isbn_columns(purchase.columns) == ["ISBN"]
    assert purchase["ISBN"].notna().sum() == titles
