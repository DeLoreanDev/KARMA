"""Tests der Auswertung anhand der Beispiele aus den KARMA-Testfällen."""

import pandas as pd
import pytest

from kbart_logic import (
    KbartList,
    accept_rows,
    compare_frames,
    compare_lists,
    find_doi_notes,
    find_isbn_columns,
    guess_kind,
    hit_rate,
    load_kbart,
    load_purchase,
    normalize_identifier,
    split_identifiers,
    write_tsv,
)

KBART_HEADER = ["publication_title", "print_identifier", "online_identifier",
                "publication_type"]


def kbart(*rows):
    """Baut eine KBART-Tabelle aus Zeilen im Format von KBART_HEADER."""
    return pd.DataFrame(list(rows), columns=KBART_HEADER)


@pytest.mark.parametrize("raw, expected", [
    ("978-3-8047-4377-9", "9783804743779"),
    ("9783804743779.0", "9783804743779"),
    ("978 3 8047 4377 9", "9783804743779"),
    ("978‑3‑8047‑4377‑9", "9783804743779"),
    ("978-0-521-86590-6$fhardback", "9780521865906"),
    ("9781009597371fhardback", "9781009597371"),
    ("080442957x", "080442957X"),
    ("0-8044-2957-X", "080442957X"),
    ("10.33196/9783704699909", "10.33196/9783704699909"),
    ("10.0000/abc", "10.0000/abc"),
    ("  ", ""),
    ("0", ""),
    ("nan", ""),
    (float("nan"), ""),
])
def test_normalize_identifier(raw, expected):
    """UC-03: Normalisierung ohne Beschädigung anderer Identifikatoren."""
    assert normalize_identifier(raw) == expected


def test_split_identifiers_removes_blanks_and_duplicates():
    """UC-03: Mehrere Werte in einer Zelle werden einzeln ausgewertet."""
    value = "978-1-108-47098-8; 978-1-108-45691-3; 978-1-108-47098-8;"
    assert split_identifiers(value) == ["9781108470988", "9781108456913"]


def test_find_isbn_columns():
    """UC-08: Alle Spalten mit ISBN im Namen werden erkannt."""
    columns = ["PPN", "ISBN", "ISBN_1", "isbn_2", "Titel"]
    assert find_isbn_columns(columns) == ["ISBN", "ISBN_1", "isbn_2"]


def test_empty_identifiers_do_not_stop_the_comparison():
    """UC-02: Zeilen ohne Identifier werden nicht zum Abbruch und nicht zum Treffer."""
    data = kbart(["leer", "", "", "Book"], ["A", "9781111111111", "", "Book"])
    purchase = pd.DataFrame({"ISBN": ["9781111111111"]})
    result = compare_frames(data, purchase, ["ISBN"])
    assert result.filtered["publication_title"].tolist() == ["A"]
    assert result.missing.empty


@pytest.mark.parametrize("kbart_value, purchase_value", [
    ("9781111111111;9782222222222", "9782222222222"),
    ("9782222222222", "9781111111111; 9782222222222"),
])
def test_semicolons_match_on_both_sides(kbart_value, purchase_value):
    """UC-03: Semikolon-Listen treffen in KBART und in Titelliste."""
    data = kbart(["S", kbart_value, "", "Book"])
    purchase = pd.DataFrame({"ISBN": [purchase_value]})
    result = compare_frames(data, purchase, ["ISBN"])
    assert len(result.filtered) == 1
    assert result.missing.empty


def test_hit_in_any_isbn_column_counts_for_the_whole_row():
    """Eine Zeile ist gefunden, wenn eine ihrer Spalten trifft."""
    data = kbart(["B", "9782222222222", "", "Book"])
    purchase = pd.DataFrame({"ISBN": ["9781111111111", "9783333333333"],
                             "ISBN_2": ["9782222222222", None]})
    result = compare_frames(data, purchase, ["ISBN", "ISBN_2"])
    assert len(result.filtered) == 1
    assert result.missing.values.tolist() == [[3, "9783333333333"]]


def test_missing_rows_use_excel_line_numbers_and_skip_empty_rows():
    """Fehlende Titel tragen die Excel-Zeile; Zeilen ohne ISBN zählen nicht."""
    data = kbart(["A", "9781111111111", "", "Book"])
    purchase = pd.DataFrame({"ISBN": ["9781111111111", None, "978-9-999-99999-9"]})
    result = compare_frames(data, purchase, ["ISBN"])
    assert result.missing.values.tolist() == [[4, "9789999999999"]]
    assert result.rows_with_isbn == 2
    assert hit_rate(result) == 50


def test_duplicate_purchase_rows_do_not_distort_the_hit_rate():
    """Die Trefferquote bezieht sich auf Zeilen der Titelliste."""
    data = kbart(["A", "9781111111111", "", "Book"])
    purchase = pd.DataFrame({"ISBN": ["9781111111111", "9781111111111"]})
    assert hit_rate(compare_frames(data, purchase, ["ISBN"])) == 100


def test_hit_rate_without_isbn_is_zero():
    """Ohne auswertbare ISBN gibt es keine Division durch null."""
    data = kbart(["A", "9781111111111", "", "Book"])
    purchase = pd.DataFrame({"ISBN": [None]})
    assert hit_rate(compare_frames(data, purchase, ["ISBN"])) == 0


def notes_for(purchase, columns=("ISBN",)):
    """Gleicht eine Titelliste ab und liefert ihre Hinweise als Listen."""
    data = kbart(["A", "9781111111111", "", "Book"])
    return compare_frames(data, pd.DataFrame(purchase), list(columns)).notes.values.tolist()


def test_row_without_any_isbn_gets_the_wiki_note():
    """UC-08: Ohne ISBN in allen Spalten erscheint die Meldung aus dem Testfall."""
    notes = notes_for({"Titel+Zusatz": ["Altdaten"], "ISBN": [None], "ISBN_1": [None]},
                      ("ISBN", "ISBN_1"))
    assert notes == [[2, "Altdaten", "Prüfen: leere ISBN, Ocu oder bestellt?"]]


def test_empty_row_note_names_the_ocu_code():
    """UC-08: Bei leerer ISBN wird die vorhandene Gattung mit ausgegeben."""
    notes = notes_for({"Titel+Zusatz": ["T"], "ISBN": [None], "BBG": ["Ocu"]})
    assert notes == [[2, "T", "Prüfen: leere ISBN, Ocu oder bestellt? (BBG: Ocu)"]]


def test_any_filled_isbn_column_prevents_the_empty_note():
    """UC-08: Eine gefüllte ISBN-Spalte genügt, auch wenn sie nicht gewählt ist."""
    notes = notes_for({"Titel+Zusatz": ["T"], "ISBN": [None], "ISBN_2": ["9781111111111"]})
    assert notes == []


def test_ocu_with_isbn_gets_no_note():
    """UC-08: Ocu mit ISBN werden nicht gesondert gemeldet."""
    assert notes_for({"Titel+Zusatz": ["T"], "ISBN": ["9782222222222"], "BBG": ["Ocu"]}) == []


@pytest.mark.parametrize("code", ["d", "D", " d "])
def test_cancelled_titles_get_a_note(code):
    """Selektionscode d steht für stornierte Titel, unabhängig von der Schreibweise."""
    notes = notes_for({"Titel+Zusatz": ["T"], "ISBN": ["9781111111111"],
                       "Selektionscode": [code]})
    assert notes == [[2, "T", "Storniert laut Selektionscode d: vor dem Abgleich entfernen"]]


def test_ordered_title_without_isbn_gets_both_notes():
    """Selektionscode a steht für bestellte Titel; beide Hinweise erscheinen."""
    notes = notes_for({"Titel+Zusatz": ["T"], "ISBN": [None], "Selektionscode": ["a"]})
    assert notes == [[2, "T", "Prüfen: leere ISBN, Ocu oder bestellt?; "
                              "Bestellt laut Selektionscode a: fehlt eventuell noch in der KBART"]]


def test_regular_titles_and_blank_rows_get_no_note():
    """Normale Titel und vollständig leere Excel-Zeilen erzeugen keinen Hinweis."""
    notes = notes_for({"Titel+Zusatz": ["T", "U", None],
                       "ISBN": ["9781111111111", "9782222222222", None],
                       "BBG": ["Oau", "Oau", None], "Selektionscode": ["z", None, None]})
    assert notes == []


def test_notes_work_without_title_and_bbg_columns():
    """Titelliste ohne Titel- und BBG-Spalte führt nicht zum Abbruch."""
    assert notes_for({"ISBN": [None], "PPN": ["1"]}) == [
        [2, "", "Prüfen: leere ISBN, Ocu oder bestellt?"]]


def test_serials_are_only_dropped_on_request():
    """Der Zeitschriftenfilter bleibt abschaltbar."""
    data = kbart(["Z", "", "9782222222222", "Serial"])
    purchase = pd.DataFrame({"ISBN": ["9782222222222"]})
    assert compare_frames(data, purchase, ["ISBN"]).filtered.empty
    assert len(compare_frames(data, purchase, ["ISBN"], drop_serials=False).filtered) == 1


def test_export_removes_float_suffix_but_keeps_other_values():
    """UC-03: Nur ein angehängtes .0 verschwindet, DOIs und Bindestriche bleiben."""
    data = kbart(["F", "9781234567890.0", "10.0000/abc", "Book"],
                 ["G", "978-1-234-56789-7", "9781234567897", "Book"])
    purchase = pd.DataFrame({"ISBN": ["9781234567890", "9781234567897"]})
    filtered = compare_frames(data, purchase, ["ISBN"]).filtered
    assert filtered["print_identifier"].tolist() == ["9781234567890", "978-1-234-56789-7"]
    assert filtered["online_identifier"].tolist() == ["10.0000/abc", "9781234567897"]


def test_compare_does_not_change_its_input():
    """UC-07: Eingabetabellen bleiben unverändert."""
    data = kbart(["F", "9781234567890.0", "", "Book"])
    before = data.copy()
    compare_frames(data, pd.DataFrame({"ISBN": ["9781234567890"]}), ["ISBN"])
    pd.testing.assert_frame_equal(data, before)


def test_quotes_and_na_values_survive_reading_and_writing(tmp_path):
    """Anführungszeichen verschmelzen keine Zeilen und NA bleibt Text."""
    source = tmp_path / "kbart.tsv"
    content = ("publication_title\tprint_identifier\tonline_identifier\n"
               '"Offenes Zitat\t9781\t\n'
               'Mit "Zitat" im Titel\t9782\t\n'
               "NA\t9783\t\n")
    source.write_text(content, encoding="utf-8")

    frame = load_kbart(source)
    assert len(frame) == 3
    assert frame["publication_title"].tolist()[2] == "NA"

    target = tmp_path / "neu.tsv"
    write_tsv(frame, target)
    assert target.read_text(encoding="utf-8") == content


def test_load_kbart_removes_byte_order_mark(tmp_path):
    """Eine Datei mit BOM behält den richtigen Namen der ersten Spalte."""
    source = tmp_path / "bom.tsv"
    source.write_text("publication_title\tprint_identifier\nA\t1\n", encoding="utf-8-sig")
    assert load_kbart(source).columns[0] == "publication_title"


def test_load_purchase_reads_numbers_without_float_suffix(tmp_path):
    """Als Zahl gespeicherte ISBNs ergeben nach dem Einlesen die richtige ISBN."""
    path = tmp_path / "kauf.xlsx"
    pd.DataFrame({"ISBN": [9780521129374, None], 2024: ["a", "b"]}).to_excel(path, index=False)
    frame = load_purchase(path)
    assert list(frame.columns) == ["ISBN", "2024"]
    assert split_identifiers(frame["ISBN"].iloc[0]) == ["9780521129374"]


@pytest.mark.parametrize("purchase", [
    {"ISBN": ["978-3-16-000000-0"], "ISBN_1": ["978-3-16-156625-7"]},
    {"ISBN": ["978-3-16-000000-0; 978-3-16-156625-7"]},
])
def test_isbn_behind_the_first_one_is_found(purchase):
    """Fehlermeldung zu 0.8.7: Weitere ISBNs einer Zeile wurden nicht ausgewertet."""
    data = kbart(["Mohr", "", "978-3-16-156625-7", "Book"])
    purchase = pd.DataFrame(purchase)
    result = compare_frames(data, purchase, find_isbn_columns(purchase.columns))
    assert len(result.filtered) == 1
    assert result.missing.empty


@pytest.mark.parametrize("intro", [
    [],
    [["Versandliste"], [], ["Kunde", "UB"], [], [], []],
    [["Liste mit ISBN"], ["Titel", "ISBN 9783161566257"], [], [], [], [], []],
])
def test_load_purchase_finds_headers_below_an_intro(tmp_path, intro):
    """Die Überschriften dürfen tiefer stehen; die Excel-Zeilen bleiben richtig."""
    path = tmp_path / "versandliste.xlsx"
    rows = intro + [["Titel", "E-ISBN"], ["A", "9781111111111"], ["B", "9789999999999"],
                    ["C", None]]
    pd.DataFrame(rows).to_excel(path, index=False, header=False)

    purchase = load_purchase(path)
    assert list(purchase.columns) == ["Titel", "E-ISBN"]
    result = compare_frames(kbart(["A", "9781111111111", "", "Book"]), purchase, ["E-ISBN"])
    assert result.missing.values.tolist() == [[len(intro) + 3, "9789999999999"]]
    assert result.notes["Zeilennummer_Kaufdatei"].tolist() == [len(intro) + 4]


def test_load_purchase_without_isbn_header_uses_the_first_row(tmp_path):
    """Ohne ISBN-Überschrift gilt wie bisher Zeile 1, auch wenn ein Titel ISBN enthält."""
    path = tmp_path / "kauf.xlsx"
    rows = [["Titel", "Nummer"], ["A", "9781111111111"], ["B", "ISBN 9782222222222"]]
    pd.DataFrame(rows).to_excel(path, index=False, header=False)
    assert list(load_purchase(path).columns) == ["Titel", "Nummer"]


def test_repeated_online_identifier_is_held_back_and_reported():
    """UC-04: Regel 1 hält gekaufte Zeilen zurück und meldet auch nicht gekaufte."""
    data = kbart(["Gut", "", "9781111111111", "Book"],
                 ["Gekauft", "", "978-2-222-22222-2", "Book"],
                 ["Gekauft", "", "9782222222222", "Book"],
                 ["Fremd", "", "9783333333333", "Book"],
                 ["Fremd", "", "9783333333333", "Book"])
    purchase = pd.DataFrame({"ISBN": ["9781111111111", "9782222222222"]})
    result = compare_frames(data, purchase, ["ISBN"])
    assert result.filtered["publication_title"].tolist() == ["Gut"]
    assert result.held_back.index.tolist() == [1, 2]
    assert result.missing.empty
    assert result.duplicates["Zeilennummer_KBART"].tolist() == [3, 4, 5, 6]
    assert result.duplicates["Meldung"].iloc[0] == (
        "Fehler: online_identifier 9782222222222 kommt 2x vor")


def test_accepted_row_is_added_with_the_kbart_structure():
    """UC-04: Eine geprüfte Zeile kommt an ihrer Stelle in die neue KBART."""
    data = kbart(["Doppelt", "", "9782222222222", "Book"],
                 ["Doppelt", "", "9782222222222", "Book"],
                 ["Gut", "", "9781111111111", "Book"])
    purchase = pd.DataFrame({"ISBN": ["9781111111111", "9782222222222"]})
    result = compare_frames(data, purchase, ["ISBN"])
    accepted = accept_rows(result, {1})
    assert accepted.index.tolist() == [1, 2]
    assert list(accepted.columns) == KBART_HEADER
    assert len(accept_rows(result, set())) == 1


@pytest.mark.parametrize("second_title, text", [
    ("Asclepius", "gleicher Titel"),
    ("Asklepios", "verschiedene Titel"),
])
def test_repeated_print_identifier_is_only_a_note(second_title, text):
    """UC-04: Regel 2 und 3 erzeugen Hinweise, die Titel werden trotzdem übernommen."""
    data = kbart(["Asclepius", "978-3-515-12197-2", "9783515122016", "Book"],
                 [second_title, "978-3-515-12197-2", "9783515114530", "Book"])
    result = compare_frames(data, pd.DataFrame({"ISBN": ["9783515121972"]}), ["ISBN"])
    assert len(result.filtered) == 2
    assert result.duplicates.empty
    assert result.print_notes["Meldung"].tolist() == [
        f"Hinweis: 2x dieselbe Print-ISBN, {text}"] * 2


def test_empty_identifiers_are_no_duplicates():
    """UC-02 und UC-04: Mehrere Zeilen ohne Identifier gelten nicht als Dopplung."""
    data = kbart(["A", "", "", "Book"], ["B", "", "", "Book"])
    result = compare_frames(data, pd.DataFrame({"ISBN": ["9781111111111"]}), ["ISBN"])
    assert result.duplicates.empty and result.print_notes.empty


def test_other_edition_with_the_same_print_isbn_is_held_back():
    """Eine nicht gekaufte Ausgabe kommt nicht über die Print-ISBN in die KBART."""
    data = kbart(["Alt", "9783161560019", "9783161531255", "Book"],
                 ["Gekauft", "9783161560019", "9783161562563", "Book"])
    both = pd.DataFrame({"ISBN": ["9783161562563"], "ISBN_1": ["9783161560019"]})
    result = compare_frames(data, both, ["ISBN", "ISBN_1"])
    assert result.filtered["publication_title"].tolist() == ["Gekauft"]
    assert result.held_back["publication_title"].tolist() == ["Alt"]
    assert result.duplicates.empty

    only_print = compare_frames(data, both, ["ISBN_1"])
    assert len(only_print.filtered) == 2


def test_quoted_kbart_is_read_without_quotes(tmp_path):
    """Stehen die Spaltennamen in Anführungszeichen, gelten diese als Begrenzer."""
    source = tmp_path / "mohr.tsv"
    source.write_text('"publication_title"\tprint_identifier\tonline_identifier\t'
                      '"publication_type"\n'
                      '"Ein ""Zitat"" im Titel"\t\t9781111111111\t"Serial"\n'
                      '"Mit\tTabulator"\t\t9782222222222\t"Monograph"\n', encoding="utf-8")
    frame = load_kbart(source)
    assert list(frame.columns) == KBART_HEADER
    assert frame["publication_title"][0] == 'Ein "Zitat" im Titel'
    purchase = pd.DataFrame({"ISBN": ["9781111111111", "9782222222222"]})
    filtered = compare_frames(frame, purchase, ["ISBN"]).filtered
    assert len(filtered) == 1

    write_tsv(filtered, source)
    assert load_kbart(source)["publication_title"].tolist() == ["Mit Tabulator"]


def test_short_name_of_the_selection_column_is_known():
    """Manche Titellisten kürzen den Selektionscode mit Sel ab."""
    notes = notes_for({"Titel": ["T"], "ISBN": ["9781111111111"], "Sel": ["d"]})
    assert notes == [[2, "T", "Storniert laut Selektionscode d: vor dem Abgleich entfernen"]]


def compare_kinds(purchase, **kinds):
    """Gleicht mehrere KBART-Tabellen ab, benannt nach der Art der Liste."""
    purchase = pd.DataFrame(purchase)
    lists = [KbartList(kind.replace("_", " "), f"{kind}.tsv", frame)
             for kind, frame in kinds.items()]
    return compare_lists(lists, purchase, find_isbn_columns(purchase.columns))


@pytest.mark.parametrize("name, kind", [
    ("CUP_Cambridge_Core_All_Books_2026-09-02.tsv", "Global"),
    ("CUP_Cambridge_Core_-_Withdrawn_Books_2026-09-02.tsv", "Withdrawn"),
    ("CUP_Cambridge_Core__All_Books_including_withdrawn_titles_2026-09-02.tsv", "Global"),
    ("Verlag_Open_Access_Books.tsv", "Open Access"),
    ("verlag-OA-books.tsv", "Open Access"),
    ("Boa_Verlag.tsv", "Global"),
])
def test_guess_kind(name, kind):
    """UC-05: Die Art der Liste wird aus dem Dateinamen vorgeschlagen."""
    assert guess_kind(name) == kind


def test_lists_are_checked_in_order_and_titles_taken_once():
    """UC-05 und UC-06: Global zuerst, Dopplungen nur einmal und mit Meldung."""
    result = compare_kinds(
        {"Titel": ["A", "B", "C"], "ISBN": ["9781111111111", "9782222222222", "9783333333333"]},
        Open_Access=kbart(["C oa", "", "9783333333333", "Book"],
                          ["A oa", "", "9781111111111", "Book"]),
        Withdrawn=kbart(["B w", "", "9782222222222", "Book"], ["A w", "", "9781111111111", "Book"]),
        Global=kbart(["A g", "", "9781111111111", "Book"]))
    assert result.filtered["publication_title"].tolist() == ["A g", "B w", "C oa"]
    assert [result.sources[label] for label in result.filtered.index] == [
        "Global", "Withdrawn", "Open Access"]
    assert result.all_found
    assert result.notes.values.tolist() == [
        [2, "A", "Sowohl in Global als auch in Withdrawn als auch in Open Access gefunden, "
                 "nur einmal übernommen"],
        [3, "B", "In Withdrawn gefunden: Zugriff prüfen, in der GOKB archiviert"]]


def test_bought_edition_wins_over_print_match_in_an_earlier_list():
    """Die gekaufte Online-ISBN zählt, auch wenn Global nur die andere Ausgabe enthält."""
    result = compare_kinds(
        {"ISBN": ["9782222222222; 9789999999999"]},
        Global=kbart(["Andere", "9789999999999", "9781111111111", "Book"]),
        Withdrawn=kbart(["Gekauft", "9789999999999", "9782222222222", "Book"]))
    assert result.filtered["publication_title"].tolist() == ["Gekauft"]
    assert result.held_back["publication_title"].tolist() == ["Andere"]


def test_duplicates_of_several_lists_keep_their_file_and_line():
    """UC-04 und UC-05: Meldungen nennen Datei und Zeile, die Auswahl bleibt eindeutig."""
    result = compare_kinds(
        {"ISBN": ["9781111111111", "9782222222222"]},
        Global=kbart(["A1", "", "9781111111111", "Book"], ["A2", "", "9781111111111", "Book"]),
        Withdrawn=kbart(["B1", "", "9782222222222", "Book"], ["B2", "", "9782222222222", "Book"]))
    assert result.duplicates[["Datei", "Zeilennummer_KBART"]].values.tolist() == [
        ["Global.tsv", 2], ["Global.tsv", 3], ["Withdrawn.tsv", 2], ["Withdrawn.tsv", 3]]
    second = result.held_back.index[3]
    assert accept_rows(result, {second})["publication_title"].tolist() == ["B2"]


def test_lists_with_different_columns_are_combined():
    """Fehlt eine Spalte in einer Liste, bleibt sie in der neuen KBART leer."""
    extra = kbart(["B", "", "9782222222222", "Book"]).assign(access_type="P")
    result = compare_kinds({"ISBN": ["9781111111111", "9782222222222"]},
                           Global=kbart(["A", "", "9781111111111", "Book"]), Withdrawn=extra)
    assert result.filtered["access_type"].tolist() == ["", "P"]


@pytest.mark.parametrize("isbns, expected", [
    (["9781111111111"], True),
    (["9781111111111", "9789999999999"], False),
    (["9781111111111", None], False),
])
def test_all_found_needs_every_row(isbns, expected):
    """UC-05: Die Erfolgsmeldung erscheint nicht, wenn eine Zeile ungeprüft bleibt."""
    result = compare_kinds({"Titel": ["T"] * len(isbns), "ISBN": isbns},
                           Global=kbart(["A", "", "9781111111111", "Book"]))
    assert result.all_found == expected


def test_find_doi_notes_marks_test_dois_and_internal_numbers():
    """UC-07: 10.5555 und 99. werden markiert, andere DOIs und Nummern nicht."""
    frame = pd.DataFrame(
        [["10.25162/9783515127288", "https://example.org/a"],
         ["10.5555/12345678", "https://example.org/b"],
         ["99.140005/9783769282023", "https://example.org/book/99.140005/9783769282023?lang=de"],
         ["10.55551/123", "https://example.org/c"],
         ["169455", "https://doi.org/10.5555/9783161484100"],
         ["", ""]], columns=["title_id", "title_url"])
    assert find_doi_notes(frame) == [
        (3, "Hinweis", "title_id", "10.5555/12345678: Test-DOI"),
        (4, "Hinweis", "title_id", "99.140005/9783769282023: keine DOI"),
        (6, "Hinweis", "title_url", "10.5555/9783161484100: Test-DOI")]


def test_find_doi_notes_without_doi_columns():
    """Fehlen alle DOI-Spalten, gibt es keine Hinweise und keinen Abbruch."""
    assert not find_doi_notes(kbart(["A", "", "9781111111111", "Book"]))
