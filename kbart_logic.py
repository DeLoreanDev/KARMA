"""
KARMA - Auswertung ohne Oberflächenbezug.

Das Modul liest KBART-Dateien und Titellisten, bereinigt Identifikatoren und
gleicht beide Dateien ab. Es kommt ohne Fenster aus und ist dadurch einzeln testbar.
"""

import csv
import re
from typing import NamedTuple

import pandas as pd


# Spalten, die in der KBART-Datei für den Abgleich vorhanden sein müssen.
REQUIRED_KBART_COLUMNS = ("online_identifier", "print_identifier")

# Spalten der Liste fehlender Titel (Format der bisherigen Berichte).
MISSING_COLUMNS = ("Zeilennummer_Kaufdatei", "Nicht_gefundene_ISBNs")

# Spalten der Hinweise zur Titelliste.
NOTE_COLUMNS = ("Zeilennummer_Kaufdatei", "Titel", "Hinweis")

# Spalten der Duplikatlisten und des Fehlerberichts für den Verlag.
DUPLICATE_COLUMNS = ("Quelle", "Datei", "Zeilennummer_KBART", "online_identifier",
                     "print_identifier", "publication_title", "Meldung")

# Arten von KBART-Listen in der Reihenfolge, in der sie geprüft werden.
GLOBAL, WITHDRAWN, OPEN_ACCESS = LIST_KINDS = ("Global", "Withdrawn", "Open Access")

WITHDRAWN_NOTE = "In Withdrawn gefunden: Zugriff prüfen, in der GOKB archiviert"

# In so vielen Zeilen am Anfang der Titelliste wird die Überschriftenzeile gesucht.
HEADER_SEARCH_ROWS = 30

EMPTY_ISBN_NOTE = "Prüfen: leere ISBN, Ocu oder bestellt?"

# Hinweise zur Spalte Selektionscode im K10plus-Download. Der Code ist nicht
# immer gepflegt; fehlt er, wird nichts gemeldet.
SELECTION_NOTES = {
    "d": "Storniert laut Selektionscode d: vor dem Abgleich entfernen",
    "a": "Bestellt laut Selektionscode a: fehlt eventuell noch in der KBART",
}

EMPTY_VALUES = {"", "0", "nan", "none", "<na>"}

# Leerraum, Bindestrich, weiches Trennzeichen und typografische Striche
SEPARATORS = re.compile(r"[\s\-­‐-―]")
FLOAT_SUFFIX = re.compile(r"\.0$")

# ISBN am Wertanfang; Anhänge wie "$fhardback" oder "fhardback" dürfen folgen.
ISBN_PREFIX = re.compile(r"(\d{13}|\d{9}[\dXx])(?![\dXx])")

# Ganze Zahl oder ISBN mit Bindestrichen, die Excel zur Kommazahl gemacht hat
FLOAT_IDENTIFIER = re.compile(r"[\dXx\-]+\.0")

# Kurze Zelle mit "ISBN", aber ohne Nummer: Überschrift statt Titel oder Wert
HEADER_CELL = re.compile(r"(?=.*isbn)(?!.*\d{9}).{1,40}", re.IGNORECASE | re.DOTALL)

# Spalten, in denen Verlage DOIs liefern, in der Reihenfolge der Prüfung.
DOI_COLUMNS = ("title_id", "doi_identifier", "title_url")

# 10.5555 ist das Präfix für Test-DOIs; echte DOIs beginnen immer mit "10.".
SUSPICIOUS_DOI = re.compile(r"(?:^|/)((10\.5555|99\.\d+)/[^\s?#]+)")


class KbartList(NamedTuple):
    """
    Eine KBART-Datei, die in den Abgleich einbezogen wird.

    Attributes:
        kind (str): Art der Liste, siehe LIST_KINDS.
        name (str): Dateiname.
        frame (pd.DataFrame): Eingelesene KBART-Datei.
    """

    kind: str
    name: str
    frame: pd.DataFrame


class Match(NamedTuple):
    """
    KBART-Zeile, die zu mindestens einer Zeile der Titelliste passt.

    Attributes:
        number (int): Position der KBART-Datei in der Prüfreihenfolge.
        label (int): Indexwert der KBART-Zeile.
        online (list): Bereinigte Werte aus online_identifier.
        prints (list): Bereinigte Werte aus print_identifier.
        by_online (set): Zeilen der Titelliste, die über online_identifier passen.
        by_print (set): Zeilen der Titelliste, die über print_identifier passen.
    """

    number: int
    label: int
    online: list
    prints: list
    by_online: set
    by_print: set


class CompareResult(NamedTuple):
    """
    Ergebnis eines Abgleichs.

    Attributes:
        filtered (pd.DataFrame): KBART-Zeilen, die zur Titelliste passen, ohne
            die zurückgehaltenen Zeilen.
        missing (pd.DataFrame): Zeilen der Titelliste ohne Treffer in der KBART.
        rows_with_isbn (int): Anzahl der Zeilen der Titelliste mit mindestens einer ISBN.
        notes (pd.DataFrame): Zeilen der Titelliste, die geprüft werden sollten.
        held_back (pd.DataFrame): Passende KBART-Zeilen, die nur nach Prüfung
            übernommen werden: mehrfach vergebener online_identifier oder andere
            Ausgabe mit derselben Print-ISBN.
        duplicates (pd.DataFrame): Alle mehrfach vergebenen online_identifier der KBART.
        print_notes (pd.DataFrame): Mehrfach vorkommende print_identifier der KBART.
        sources (dict): Bezeichnung der KBART-Datei je Indexwert der Treffer.
        all_found (bool): True, wenn jede Zeile der Titelliste gefunden wurde.
    """

    filtered: pd.DataFrame
    missing: pd.DataFrame
    rows_with_isbn: int
    notes: pd.DataFrame
    held_back: pd.DataFrame
    duplicates: pd.DataFrame
    print_notes: pd.DataFrame
    sources: dict
    all_found: bool


def normalize_identifier(value):
    """
    Bereinigt einen einzelnen Identifikator.

    ISBNs werden auf Ziffern und ein großes X reduziert. Andere Werte wie DOIs
    bleiben bis auf äußeren Leerraum unverändert.

    Parameters:
        value: Wert aus einer Tabellenzelle.

    Returns:
        str: Bereinigter Wert oder ein leerer Text, wenn die Zelle leer ist.
    """
    if pd.isna(value):
        return ""
    text = str(value).strip()
    cleaned = FLOAT_SUFFIX.sub("", SEPARATORS.sub("", text))
    if cleaned.lower() in EMPTY_VALUES:
        return ""
    match = ISBN_PREFIX.match(cleaned)
    return match.group(1).upper() if match else text


def split_identifiers(value):
    """
    Zerlegt eine Zelle an Semikolons in bereinigte Identifikatoren.

    Parameters:
        value: Wert aus einer Tabellenzelle.

    Returns:
        list: Bereinigte Werte ohne Leereinträge und Dopplungen.
    """
    if pd.isna(value):
        return []
    parts = (normalize_identifier(part) for part in str(value).split(";"))
    return list(dict.fromkeys(part for part in parts if part))


def find_isbn_columns(columns):
    """
    Sucht alle Spalten, die "ISBN" im Namen tragen.

    Parameters:
        columns (iterable): Spaltennamen.

    Returns:
        list: Passende Spaltennamen in der ursprünglichen Reihenfolge.
    """
    return [name for name in columns if "isbn" in str(name).lower()]


def row_identifiers(frame, columns):
    """
    Sammelt je Tabellenzeile die Identifikatoren der angegebenen Spalten.

    Parameters:
        frame (pd.DataFrame): Auszuwertende Tabelle.
        columns (iterable): Zu lesende Spalten.

    Returns:
        list: Eine Liste bereinigter Werte je Zeile.
    """
    rows = [[] for _ in range(len(frame))]
    for column in columns:
        for row, value in zip(rows, frame[column]):
            row.extend(split_identifiers(value))
    return [list(dict.fromkeys(row)) for row in rows]


def clean_float_identifier(value):
    """
    Entfernt ein angehängtes ".0" von Identifikatoren, die als Zahl gelesen wurden.

    Parameters:
        value: Wert aus einer Tabellenzelle.

    Returns:
        Wert ohne ".0"; andere Werte bleiben unverändert.
    """
    if isinstance(value, str) and FLOAT_IDENTIFIER.fullmatch(value.strip()):
        return FLOAT_SUFFIX.sub("", value.strip())
    return value


def column_text(frame, pattern):
    """
    Liest die erste Spalte, deren Name zum Muster passt, als bereinigten Text.

    Parameters:
        frame (pd.DataFrame): Auszuwertende Tabelle.
        pattern (str): Regulärer Ausdruck für den Namen, ohne Groß-/Kleinschreibung.

    Returns:
        list: Ein Text je Zeile; leere Texte, wenn es keine passende Spalte gibt.
    """
    for name in frame.columns:
        if re.search(pattern, str(name), re.IGNORECASE):
            return ["" if pd.isna(value) else str(value).strip() for value in frame[name]]
    return [""] * len(frame)


def purchase_note(isbns, bbg, selection):
    """
    Bestimmt den Hinweis für eine Zeile der Titelliste.

    Parameters:
        isbns (list): Bereinigte ISBNs der Zeile.
        bbg (str): Bibliographische Gattung aus der Spalte BBG.
        selection (str): Wert der Spalte Selektionscode.

    Returns:
        str: Hinweistext oder ein leerer Text, wenn die Zeile unauffällig ist.
    """
    notes = []
    if not isbns:
        notes.append(f"{EMPTY_ISBN_NOTE} (BBG: {bbg})" if bbg else EMPTY_ISBN_NOTE)
    if selection.lower() in SELECTION_NOTES:
        notes.append(SELECTION_NOTES[selection.lower()])
    return "; ".join(notes)


def find_purchase_notes(purchase_df, isbn_columns):
    """
    Sucht Zeilen der Titelliste ohne ISBN sowie stornierte und bestellte Titel.

    Leere ISBN-Felder werden über alle ISBN-Spalten geprüft, damit die Auswahl
    einer einzelnen Spalte keine falschen Meldungen erzeugt. Vollständig leere
    Zeilen bleiben unberücksichtigt.

    Parameters:
        purchase_df (pd.DataFrame): Eingelesene Titelliste.
        isbn_columns (list): Für den Abgleich gewählte Spalten.

    Returns:
        pd.DataFrame: Hinweise mit Excel-Zeile, Titel und Text.
    """
    rows = row_identifiers(purchase_df, find_isbn_columns(purchase_df.columns) or isbn_columns)
    titles = column_text(purchase_df, "titel")
    bbgs = column_text(purchase_df, "bbg")
    selections = column_text(purchase_df, r"selektionscode|^sel$")
    filled = purchase_df.notna().any(axis=1)

    notes = []
    for label, row, title, bbg, selection, has_data in zip(
            purchase_df.index, rows, titles, bbgs, selections, filled):
        note = purchase_note(row, bbg, selection) if has_data else ""
        if note:
            # +2: Excel zählt ab 1 und die erste Zeile enthält die Überschriften.
            notes.append((label + 2, title, note))
    return pd.DataFrame(notes, columns=NOTE_COLUMNS)


def repeated_positions(rows):
    """
    Sucht Identifikatoren, die in mehreren Zeilen stehen.

    Parameters:
        rows (list): Eine Liste bereinigter Werte je Zeile.

    Returns:
        dict: Zeilenpositionen je mehrfach vorkommendem Identifikator.
    """
    positions = {}
    for position, row in enumerate(rows):
        for identifier in row:
            positions.setdefault(identifier, []).append(position)
    return {identifier: found for identifier, found in positions.items() if len(found) > 1}


def duplicate_table(kbart_df, entries):
    """
    Stellt gemeldete KBART-Zeilen mit Zeilennummer und Meldung zusammen.

    Parameters:
        kbart_df (pd.DataFrame): Eingelesene KBART-Datei.
        entries (list): Paare aus Zeilenposition und Meldung.

    Returns:
        pd.DataFrame: Tabelle mit DUPLICATE_COLUMNS und dem Index der KBART.
    """
    table = kbart_df.iloc[[position for position, _ in entries]]
    table = table.reindex(columns=DUPLICATE_COLUMNS, fill_value="")
    table["Zeilennummer_KBART"] = table.index + 2
    table["Meldung"] = [message for _, message in entries]
    return table


def find_duplicates(kbart_df):
    """
    Sucht online_identifier, die in mehreren KBART-Zeilen stehen.

    Parameters:
        kbart_df (pd.DataFrame): Eingelesene KBART-Datei.

    Returns:
        pd.DataFrame: Alle betroffenen Zeilen mit Fehlermeldung.
    """
    rows = row_identifiers(kbart_df, ("online_identifier",))
    return duplicate_table(kbart_df, [
        (position, f"Fehler: online_identifier {identifier} kommt {len(found)}x vor")
        for identifier, found in repeated_positions(rows).items()
        for position in found
    ])


def find_print_notes(kbart_df):
    """
    Sucht print_identifier, die in mehreren KBART-Zeilen stehen.

    Das ist erlaubt und wird nur zur Prüfung angezeigt. Zeilen mit demselben
    online_identifier fehlen hier, weil find_duplicates sie bereits meldet.

    Parameters:
        kbart_df (pd.DataFrame): Eingelesene KBART-Datei.

    Returns:
        pd.DataFrame: Alle betroffenen Zeilen mit Hinweistext.
    """
    online = row_identifiers(kbart_df, ("online_identifier",))
    titles = [title.casefold() for title in column_text(kbart_df, "publication_title")]
    entries = []
    rows = row_identifiers(kbart_df, ("print_identifier",))
    for found in repeated_positions(rows).values():
        if online[found[0]] and all(online[position] == online[found[0]] for position in found):
            continue
        same_title = len({titles[position] for position in found}) == 1
        message = (f"Hinweis: {len(found)}x dieselbe Print-ISBN, "
                   f"{'gleicher Titel' if same_title else 'verschiedene Titel'}")
        entries.extend((position, message) for position in found)
    return duplicate_table(kbart_df, entries)


def find_doi_notes(kbart_df):
    """
    Markiert Test-DOIs (10.5555) und Nummern mit 99., die keine DOI sind.

    Geprüft wird nur die Schreibweise, ohne Abfrage bei doi.org. Je Zeile wird
    höchstens ein Wert gemeldet.

    Parameters:
        kbart_df (pd.DataFrame): Eingelesene KBART-Datei.

    Returns:
        list: Zeile, Art, Spalte und Meldung je Fund, wie bei gokb.Validation.
    """
    notes = {}
    for column in DOI_COLUMNS:
        if column not in kbart_df.columns:
            continue
        for label, value in kbart_df[column].items():
            match = SUSPICIOUS_DOI.search(str(value).strip())
            if match and label not in notes:
                text = "Test-DOI" if match.group(2) == "10.5555" else "keine DOI"
                notes[label] = (label + 2, "Hinweis", column, f"{match.group(1)}: {text}")
    return [notes[label] for label in sorted(notes)]


def guess_kind(name):
    """
    Schlägt anhand des Dateinamens die Art einer KBART-Datei vor.

    Parameters:
        name (str): Dateiname.

    Returns:
        str: Eintrag aus LIST_KINDS; im Zweifel Global.
    """
    text = re.sub(r"[\W_]+", " ", name.lower())
    if "withdrawn" in text and not re.search(r"includ\w* withdrawn", text):
        return WITHDRAWN
    return OPEN_ACCESS if re.search(r"\bopen ?access\b|\boa\b", text) else GLOBAL


def list_labels(lists):
    """
    Bezeichnet jede KBART-Datei mit ihrer Art, bei gleicher Art zusätzlich mit dem Namen.

    Parameters:
        lists (list): KBART-Dateien als KbartList.

    Returns:
        list: Eine Bezeichnung je Datei.
    """
    kinds = [entry.kind for entry in lists]
    return [entry.kind if kinds.count(entry.kind) == 1 else f"{entry.kind} ({entry.name})"
            for entry in lists]


def match_lists(lists, purchase_rows):
    """
    Sucht in allen KBART-Dateien die Zeilen, die zur Titelliste passen.

    Parameters:
        lists (list): KBART-Dateien als KbartList in der Prüfreihenfolge.
        purchase_rows (list): Bereinigte ISBNs je Zeile der Titelliste.

    Returns:
        list: Treffer als Match in der Reihenfolge der Dateien.
    """
    lookup = {}
    for position, row in enumerate(purchase_rows):
        for isbn in row:
            lookup.setdefault(isbn, set()).add(position)

    matches = []
    for number, entry in enumerate(lists):
        for label, online, prints in zip(
                entry.frame.index,
                row_identifiers(entry.frame, ("online_identifier",)),
                row_identifiers(entry.frame, ("print_identifier",))):
            by_online = set().union(*(lookup.get(isbn, ()) for isbn in online))
            by_print = set().union(*(lookup.get(isbn, ()) for isbn in prints))
            if by_online or by_print:
                matches.append(Match(number, label, online, prints, by_online, by_print))
    return matches


def found_in(matches):
    """
    Bestimmt je Zeile der Titelliste die KBART-Dateien, die den Titel enthalten.

    Passt irgendwo die Online-ISBN, zählen Treffer allein über die Print-ISBN nicht,
    weil sie zu einer anderen Ausgabe gehören können.

    Parameters:
        matches (list): Treffer aus match_lists.

    Returns:
        dict: Sortierte Positionen der Dateien je Zeile; die erste wird verwendet.
    """
    online, prints = {}, {}
    for match in matches:
        for position in match.by_online:
            online.setdefault(position, set()).add(match.number)
        for position in match.by_print:
            prints.setdefault(position, set()).add(match.number)
    return {position: sorted(numbers) for position, numbers in {**prints, **online}.items()}


def select_rows(matches, found, duplicate_labels):
    """
    Verteilt die Treffer auf übernommene und zurückgehaltene KBART-Zeilen.

    Jeder Titel stammt aus der ersten Datei, die ihn enthält. Zurückgehalten werden
    mehrfach vergebene online_identifier sowie Ausgaben, die nur über die Print-ISBN
    einer anderen, gekauften Ausgabe passen.

    Parameters:
        matches (list): Treffer aus match_lists.
        found (dict): Dateien je Zeile der Titelliste aus found_in.
        duplicate_labels (set): Indexwerte mit mehrfach vergebenem online_identifier.

    Returns:
        tuple: Indexwerte der übernommenen und der zurückgehaltenen Zeilen.
    """
    bought_prints = {isbn for match in matches if match.by_online for isbn in match.prints}
    taken, held_back, used = [], [], {}
    for match in matches:
        other_edition = not match.by_online and not bought_prints.isdisjoint(match.prints)
        if not other_edition and all(found[position][0] != match.number
                                     for position in match.by_online | match.by_print):
            continue
        # Dieselbe Online-ISBN darf nicht aus zwei Dateien stammen.
        if any(used.setdefault(isbn, match.number) != match.number for isbn in match.online):
            continue
        is_held = other_edition or match.label in duplicate_labels
        (held_back if is_held else taken).append(match.label)
    return taken, held_back


def find_source_notes(purchase_df, found, lists):
    """
    Meldet Titel aus der Withdrawn-Liste und Titel, die in mehreren Dateien stehen.

    Parameters:
        purchase_df (pd.DataFrame): Eingelesene Titelliste.
        found (dict): Dateien je Zeile der Titelliste aus found_in.
        lists (list): KBART-Dateien als KbartList in der Prüfreihenfolge.

    Returns:
        pd.DataFrame: Hinweise mit Excel-Zeile, Titel und Text.
    """
    labels = list_labels(lists)
    titles = column_text(purchase_df, "titel")
    notes = []
    for position, numbers in sorted(found.items()):
        row = (purchase_df.index[position] + 2, titles[position])
        if len(numbers) > 1:
            names = " als auch in ".join(labels[number] for number in numbers)
            notes.append((*row, f"Sowohl in {names} gefunden, nur einmal übernommen"))
        elif lists[numbers[0]].kind == WITHDRAWN:
            notes.append((*row, WITHDRAWN_NOTE))
    return pd.DataFrame(notes, columns=NOTE_COLUMNS)


def prepare_lists(lists, drop_serials):
    """
    Sortiert die KBART-Dateien nach Art und vergibt eindeutige Indexwerte.

    Parameters:
        lists (list): KBART-Dateien als KbartList.
        drop_serials (bool): Zeitschriften entfernen.

    Returns:
        tuple: Vorbereitete Dateien, Tabelle der Fehler und Tabelle der Print-Hinweise.
    """
    ordered = sorted(lists, key=lambda entry: LIST_KINDS.index(entry.kind))
    prepared, duplicates, print_notes = [], [], []
    offset = 0
    for entry, label in zip(ordered, list_labels(ordered)):
        frame = entry.frame
        if drop_serials and "publication_type" in frame.columns:
            frame = frame[frame["publication_type"] != "Serial"]
        for tables, find in ((duplicates, find_duplicates), (print_notes, find_print_notes)):
            table = find(frame).assign(Quelle=label, Datei=entry.name)
            tables.append(table.set_axis(table.index + offset, axis=0))
        prepared.append(entry._replace(frame=frame.set_axis(frame.index + offset, axis=0)))
        offset += len(entry.frame)
    return prepared, pd.concat(duplicates), pd.concat(print_notes)


def compare_lists(lists, purchase_df, isbn_columns, drop_serials=True):
    """
    Gleicht eine oder mehrere KBART-Dateien gegen eine Titelliste ab.

    Die Dateien werden in der Reihenfolge von LIST_KINDS geprüft. Bereits gefundene
    Titel werden in späteren Dateien nicht erneut übernommen. Eine Zeile der Titelliste
    gilt als gefunden, sobald eine ihrer ISBNs in einer KBART vorkommt.

    Parameters:
        lists (list): KBART-Dateien als KbartList, mindestens eine.
        purchase_df (pd.DataFrame): Eingelesene Titelliste.
        isbn_columns (list): Auszuwertende Spalten der Titelliste.
        drop_serials (bool): Zeitschriften vor dem Abgleich entfernen.

    Returns:
        CompareResult: Treffer, fehlende Zeilen, Hinweise und Duplikate.
    """
    lists, duplicates, print_notes = prepare_lists(lists, drop_serials)
    purchase_rows = row_identifiers(purchase_df, isbn_columns)
    matches = match_lists(lists, purchase_rows)
    found = found_in(matches)
    taken, held_back = select_rows(matches, found, set(duplicates.index))

    hits = pd.concat([
        entry.frame.loc[[match.label for match in matches if match.number == number]]
        for number, entry in enumerate(lists)]).fillna("")
    for column in REQUIRED_KBART_COLUMNS:
        hits[column] = hits[column].map(clean_float_identifier)

    # +2: Excel zählt ab 1 und die erste Zeile enthält die Überschriften.
    missing = [(purchase_df.index[position] + 2, "; ".join(row))
               for position, row in enumerate(purchase_rows) if row and position not in found]
    notes = pd.concat([find_purchase_notes(purchase_df, isbn_columns),
                       find_source_notes(purchase_df, found, lists)])
    return CompareResult(
        filtered=hits.loc[taken],
        missing=pd.DataFrame(missing, columns=MISSING_COLUMNS),
        rows_with_isbn=sum(1 for row in purchase_rows if row),
        notes=notes.sort_values(NOTE_COLUMNS[0], kind="stable", ignore_index=True),
        held_back=hits.loc[held_back],
        duplicates=duplicates,
        print_notes=print_notes,
        sources={label: name for entry, name in zip(lists, list_labels(lists))
                 for label in entry.frame.index},
        all_found=0 < purchase_df.notna().any(axis=1).sum() == len(found),
    )


def compare_frames(kbart_df, purchase_df, isbn_columns, drop_serials=True):
    """
    Gleicht eine einzelne KBART-Tabelle gegen eine Titelliste ab.

    Parameters:
        kbart_df (pd.DataFrame): Eingelesene KBART-Datei.
        purchase_df (pd.DataFrame): Eingelesene Titelliste.
        isbn_columns (list): Auszuwertende Spalten der Titelliste.
        drop_serials (bool): Zeitschriften vor dem Abgleich entfernen.

    Returns:
        CompareResult: Ergebnis wie bei compare_lists.
    """
    return compare_lists([KbartList(GLOBAL, "", kbart_df)], purchase_df, isbn_columns,
                         drop_serials)


def accept_rows(result, labels):
    """
    Ergänzt die Treffer um geprüfte, zunächst zurückgehaltene KBART-Zeilen.

    Parameters:
        result (CompareResult): Ergebnis eines Abgleichs.
        labels (iterable): Indexwerte der zu übernehmenden Zeilen aus held_back.

    Returns:
        pd.DataFrame: Treffer in der Reihenfolge der KBART.
    """
    accepted = result.held_back.loc[sorted(labels)]
    return pd.concat([result.filtered, accepted]).sort_index()


def hit_rate(result):
    """
    Berechnet den Anteil der gefundenen Zeilen der Titelliste.

    Parameters:
        result (CompareResult): Ergebnis eines Abgleichs.

    Returns:
        float: Anteil in Prozent; 0, wenn keine Zeile eine ISBN enthält.
    """
    if not result.rows_with_isbn:
        return 0.0
    found = result.rows_with_isbn - len(result.missing)
    return found / result.rows_with_isbn * 100


def load_kbart(path):
    """
    Liest eine KBART-Datei buchstabengetreu ein.

    Anführungszeichen gelten als normale Zeichen, weil KBART kein Quoting kennt.
    Sonst können Zeilen verschmelzen. Nur wenn schon die Spaltennamen in
    Anführungszeichen stehen (Mohr Siebeck), werden sie als Begrenzer entfernt.
    Werte wie "NA" bleiben Text.

    Parameters:
        path (str): Pfad zur tabulatorgetrennten Datei.

    Returns:
        pd.DataFrame: Tabelle, in der jede Zelle Text ist.
    """
    with open(path, encoding="utf-8-sig") as source:
        quoting = csv.QUOTE_MINIMAL if '"' in source.readline() else csv.QUOTE_NONE
    frame = pd.read_csv(path, sep="\t", dtype=str, encoding="utf-8-sig",
                        quoting=quoting, na_filter=False)
    return frame.fillna("")


def find_header_row(preview):
    """
    Sucht die Zeile mit den Spaltenüberschriften einer Titelliste.

    Gesucht wird die erste Zeile mit "ISBN" in einer kurzen Zelle. Zeilen mit
    mehreren gefüllten Zellen haben Vorrang vor einzelnen Textzeilen im Vorspann.

    Parameters:
        preview (pd.DataFrame): Anfang des Tabellenblatts ohne Überschriften.

    Returns:
        int: Position der Überschriftenzeile; 0, wenn keine Zeile passt.
    """
    single_cells = []
    for position, row in enumerate(preview.itertuples(index=False)):
        cells = [str(cell).strip() for cell in row if not pd.isna(cell)]
        if any(HEADER_CELL.fullmatch(cell) for cell in cells):
            if len(cells) > 1:
                return position
            single_cells.append(position)
    return single_cells[0] if single_cells else 0


def load_purchase(path):
    """
    Liest das erste Tabellenblatt einer Titelliste als Text ein.

    Die Überschriften dürfen unter einem Vorspann stehen. Der Index ist so
    verschoben, dass Indexwert + 2 immer die Zeilennummer in Excel ergibt.

    Parameters:
        path (str): Pfad zur Excel-Datei.

    Returns:
        pd.DataFrame: Tabelle mit Spaltennamen und Zellen als Text.
    """
    with pd.ExcelFile(path) as workbook:
        preview = workbook.parse(header=None, dtype=str, nrows=HEADER_SEARCH_ROWS)
        header = find_header_row(preview)
        frame = workbook.parse(header=header, dtype=str)
    frame.columns = [str(name) for name in frame.columns]
    frame.index = pd.RangeIndex(header, header + len(frame))
    return frame


def write_tsv(frame, path):
    """
    Schreibt eine Tabelle ohne Quoting als tabulatorgetrennte UTF-8-Datei.

    Tabulatoren und Umbrüche innerhalb einer Zelle werden zu Leerzeichen.

    Parameters:
        frame (pd.DataFrame): Zu schreibende Tabelle.
        path (str): Zielpfad.
    """
    with open(path, "w", encoding="utf-8", newline="") as target:
        target.write("\t".join(str(name) for name in frame.columns) + "\n")
        for row in frame.itertuples(index=False):
            cells = ("" if pd.isna(cell) else re.sub(r"[\t\r\n]+", " ", str(cell))
                     for cell in row)
            target.write("\t".join(cells) + "\n")
