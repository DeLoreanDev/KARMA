"""
Abnahmetests mit den echten Listen aus den KARMA-Testfällen.

Die Dateien sind nicht versioniert. Ohne den Ordner testdaten/ werden die Tests
übersprungen. Die Kaufdatei hat 286 Zeilen; die Sollwerte im Wiki beruhen auf einer
von Hand bereinigten Fassung mit 283 Titeln (ohne die Zeilen 116, 147 und 264).
"""

from pathlib import Path

import pytest

from kbart_logic import (
    KbartList,
    compare_frames,
    compare_lists,
    find_doi_notes,
    find_isbn_columns,
    guess_kind,
    load_kbart,
    load_purchase,
)

DATA = Path(__file__).resolve().parent.parent / "testdaten"
PURCHASE = DATA / "Cambridge_einzeltitel_Stand_2026_09_02.xlsx"
PURCHASE_283 = DATA / "Cambridge_einzeltitel_283.xlsx"
CURRENT = DATA / "CUP_Cambridge_Core_All_Books_2026-09-02.tsv"
WITHDRAWN = DATA / "CUP_Cambridge_Core_-_Withdrawn_Books_2026-09-02.tsv"
COMBINED = DATA / "CUP_Cambridge_Core__All_Books_including_withdrawn_titles_2026-09-02.tsv"
BIBLIOSCOUT = DATA / "BiblioScout_Global_AllBooks.tsv"

pytestmark = pytest.mark.skipif(not PURCHASE.exists(), reason="testdaten/ fehlt")


def run(path, purchase_path=PURCHASE):
    """Gleicht eine KBART-Datei über alle ISBN-Spalten mit der Kaufdatei ab."""
    purchase = load_purchase(purchase_path)
    return compare_frames(load_kbart(path), purchase, find_isbn_columns(purchase.columns))


def missing_isbns(result):
    """Liefert alle ISBNs aus der Liste fehlender Zeilen."""
    return {isbn for cell in result.missing["Nicht_gefundene_ISBNs"]
            for isbn in cell.split("; ")}


# Die vier im Wiki genannten, zurückgezogenen Titel
WITHDRAWN_ISBNS = {"9789048544653", "9789048544974", "9781139164726", "9780511800290"}


def test_current_list_misses_exactly_the_withdrawn_titles():
    """UC-05: Die vier zurückgezogenen Titel fehlen in der laufenden Liste."""
    assert WITHDRAWN_ISBNS <= missing_isbns(run(CURRENT))


def test_withdrawn_list_finds_the_withdrawn_titles():
    """UC-05: Die Withdrawn-Liste enthält genau die vier zurückgezogenen Titel."""
    result = run(WITHDRAWN)
    assert len(result.filtered) == 4
    assert not WITHDRAWN_ISBNS & missing_isbns(result)


def test_combined_list_contains_the_withdrawn_titles():
    """UC-05: Die Kombi-Liste enthält auch die zurückgezogenen Titel."""
    assert not WITHDRAWN_ISBNS & missing_isbns(run(COMBINED))


@pytest.mark.parametrize("path, hits, missing", [
    (CURRENT, 280, 5),
    (WITHDRAWN, 4, 281),
    (COMBINED, 284, 1),
])
def test_unfiltered_purchase_file_counts(path, hits, missing):
    """Die unbereinigte Kaufdatei mit 286 Zeilen liefert feste Ergebnisse."""
    result = run(path)
    assert (len(result.filtered), len(result.missing)) == (hits, missing)


@pytest.mark.skipif(not PURCHASE_283.exists(), reason="283er-Kaufdatei fehlt")
@pytest.mark.parametrize("path, expected_file, missing", [
    (CURRENT, "kbart_gefiltert_nurlaufendegeprüft.tsv", 4),
    (WITHDRAWN, "kbart_gefiltert_nurwithdrawngeprüft.tsv", 279),
    (COMBINED, "kbart_gefiltert_laufendundwithdrawn.tsv", 0),
])
def test_cleaned_purchase_file_matches_wiki_results(path, expected_file, missing):
    """Mit 283 Titeln entstehen genau die KBART-Dateien aus dem Wiki."""
    result = run(path, PURCHASE_283)
    expected = load_kbart(DATA / expected_file)
    assert sorted(result.filtered["online_identifier"]) == sorted(expected["online_identifier"])
    assert len(result.missing) == missing


@pytest.mark.skipif(not PURCHASE_283.exists(), reason="283er-Kaufdatei fehlt")
def test_cleaned_purchase_file_reports_wiki_line_numbers():
    """Die fehlenden Titel stehen in denselben Excel-Zeilen wie im Wiki."""
    result = run(CURRENT, PURCHASE_283)
    assert result.missing["Zeilennummer_Kaufdatei"].tolist() == [44, 67, 276, 282]


CANCELLED_NOTE = "Storniert laut Selektionscode d: vor dem Abgleich entfernen"
ORDERED_NOTE = "Bestellt laut Selektionscode a: fehlt eventuell noch in der KBART"


def test_unfiltered_purchase_file_notes():
    """UC-08: Stornierter Titel, bestellte Titel und der Ocu ohne ISBN werden gemeldet."""
    notes = run(CURRENT).notes
    assert notes["Zeilennummer_Kaufdatei"].tolist() == [116, 173, 196, 264]
    assert notes["Hinweis"].tolist() == [
        CANCELLED_NOTE,
        ORDERED_NOTE,
        ORDERED_NOTE,
        "Prüfen: leere ISBN, Ocu oder bestellt? (BBG: Ocu)",
    ]


@pytest.mark.skipif(not PURCHASE_283.exists(), reason="283er-Kaufdatei fehlt")
def test_cleaned_purchase_file_only_reports_ordered_titles():
    """Nach der Bereinigung von Hand bleiben nur die beiden bestellten Titel."""
    notes = run(CURRENT, PURCHASE_283).notes
    assert notes["Zeilennummer_Kaufdatei"].tolist() == [171, 194]
    assert notes["Hinweis"].tolist() == [ORDERED_NOTE, ORDERED_NOTE]


def test_all_lines_of_biblioscout_are_read():
    """Anführungszeichen in Titeln dürfen keine Zeilen verschlucken."""
    assert len(load_kbart(BIBLIOSCOUT)) == 4617


def test_biblioscout_duplicates():
    """UC-04: Schorn ist der einzige Fehler, VersVG und Asclepius sind Hinweise."""
    result = run(BIBLIOSCOUT)
    assert result.duplicates["Zeilennummer_KBART"].tolist() == [3679, 3680, 3681]

    notes = result.print_notes
    versvg = notes[notes["print_identifier"] == "978-3-7046-6781-6"]
    assert versvg["Zeilennummer_KBART"].tolist() == [3188, *range(4263, 4273)]
    asclepius = notes[notes["print_identifier"] == "978-3-515-12197-2"]
    assert len(asclepius) == 2
    assert asclepius["Meldung"].str.endswith("verschiedene Titel").all()


@pytest.mark.parametrize("path", [CURRENT, WITHDRAWN, COMBINED])
def test_cambridge_lists_have_no_repeated_online_identifier(path):
    """UC-04: In den Cambridge-Listen wird nichts zurückgehalten."""
    result = run(path)
    assert result.duplicates.empty
    assert result.held_back.empty


def run_lists(*paths):
    """Gleicht mehrere KBART-Dateien gemeinsam mit den 283 Titeln ab."""
    purchase = load_purchase(PURCHASE_283)
    lists = [KbartList(guess_kind(path.name), path.name, load_kbart(path)) for path in paths]
    return compare_lists(lists, purchase, find_isbn_columns(purchase.columns))


@pytest.mark.skipif(not PURCHASE_283.exists(), reason="283er-Kaufdatei fehlt")
def test_current_and_withdrawn_list_give_the_combined_wiki_result():
    """UC-05: Zwei Listen zusammen ergeben dieselben 283 Titel wie die Kombi-Liste."""
    result = run_lists(WITHDRAWN, CURRENT)
    expected = load_kbart(DATA / "kbart_gefiltert_laufendundwithdrawn.tsv")
    assert sorted(result.filtered["online_identifier"]) == sorted(expected["online_identifier"])
    assert result.all_found
    withdrawn = result.notes[result.notes["Hinweis"].str.startswith("In Withdrawn")]
    assert withdrawn["Zeilennummer_Kaufdatei"].tolist() == [44, 67, 276, 282]


@pytest.mark.skipif(not PURCHASE_283.exists(), reason="283er-Kaufdatei fehlt")
def test_overlapping_lists_do_not_repeat_titles():
    """UC-06: Kombi-Liste und Withdrawn-Liste enthalten dieselben vier Titel."""
    result = run_lists(COMBINED, WITHDRAWN)
    assert len(result.filtered) == 283
    assert result.filtered["online_identifier"].is_unique
    assert result.notes["Hinweis"].str.startswith("Sowohl in Global als auch").sum() == 4


@pytest.mark.parametrize("path, lines", [
    (BIBLIOSCOUT, [233, 494, 1311, 3053, 3123, 3423, 3424]),
    (CURRENT, []),
])
def test_suspicious_dois(path, lines):
    """UC-07: BiblioScout enthält sieben Nummern mit 99., Cambridge keine."""
    assert [note[0] for note in find_doi_notes(load_kbart(path))] == lines
