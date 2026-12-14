"""
KARMA - Zugriff auf die GOKB.

Anbietersuche und KBART-Validator der GOKB sind ohne Anmeldung nutzbar. Die Suche
überträgt nur den Suchbegriff, der Validator die KBART-Datei des Verlags. Titellisten
werden nie übertragen.
"""

import json
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import NamedTuple


SEARCH_URL = "https://gokb.org/gokb/api/suggest"
PROVIDER_URL = "https://gokb.org/gokb-ui/provider/{}?tab=information"
VALIDATOR_URL = "https://gokb.org/gokb-ui/kbart-validator"

# Adresse, die auch die Validator-Seite verwendet. Sie ist nicht dokumentiert.
VALIDATION_URL = "https://gokb.org/gokb/validation/kbart"

TIMEOUT_SECONDS = 15

# Große KBART-Dateien brauchen im Validator mehrere Minuten.
VALIDATION_TIMEOUT_SECONDS = 1200


class Validation(NamedTuple):
    """
    Ergebnis der Prüfung einer KBART-Datei.

    Attributes:
        valid (bool): True, wenn die Datei keine Fehler enthält.
        entries (list): Zeile, Art, Spalte und Meldung je Befund, Fehler zuerst.
    """

    valid: bool
    entries: list


def find_providers(name):
    """
    Sucht Anbieter und Verlage in der GOKB.

    Parameters:
        name (str): Name oder Namensteil des Verlags.

    Returns:
        dict: Adresse der GOKB-Seite je Anbietername, beste Treffer zuerst.

    Raises:
        OSError: Die GOKB ist nicht erreichbar.
        ValueError: Die Antwort ist nicht lesbar.
    """
    query = urllib.parse.urlencode({"componentType": "Org", "q": name, "max": 10})
    with urllib.request.urlopen(f"{SEARCH_URL}?{query}", timeout=TIMEOUT_SECONDS) as response:
        records = json.load(response).get("records", [])
    return {record["name"]: PROVIDER_URL.format(record["id"])
            for record in records if record.get("status") == "Current"}


def validate_kbart(path):
    """
    Prüft eine KBART-Datei mit dem Validator der GOKB.

    Parameters:
        path (str): Pfad zur KBART-Datei.

    Returns:
        Validation: Ergebnis mit allen Fehlern und Warnungen.

    Raises:
        OSError: Die Datei ist nicht lesbar oder die GOKB nicht erreichbar.
        ValueError: Die Antwort ist nicht lesbar.
    """
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="submissionFile"; filename="kbart.tsv"\r\n'
            "Content-Type: text/tab-separated-values\r\n\r\n").encode("ascii")
    body += Path(path).read_bytes() + f"\r\n--{boundary}--\r\n".encode("ascii")
    request = urllib.request.Request(VALIDATION_URL, data=body, headers={
        "Accept": "application/json",
        "Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(request, timeout=VALIDATION_TIMEOUT_SECONDS) as response:
        answer = json.load(response)
    if "report" not in answer:
        raise ValueError("Die Antwort des Validators enthält kein Prüfergebnis.")
    return read_report(answer["report"])


def read_report(report):
    """
    Übersetzt den Bericht des Validators in eine Liste von Befunden.

    Parameters:
        report (dict): Bericht aus der Antwort der GOKB.

    Returns:
        Validation: Ergebnis mit allen Fehlern und Warnungen.
    """
    entries = []
    for kind, key in (("Fehler", "errors"), ("Warnung", "warnings")):
        findings = report.get(key, {})
        for name, text in (("missingColumns", "Spalte fehlt"),
                           ("invalidColumns", "Spalte ist ungültig")):
            entries.extend(("", kind, column, text) for column in findings.get(name) or [])
        for row, columns in sorted((findings.get("rows") or {}).items(),
                                   key=lambda item: int(item[0])):
            # +1: Der Validator zählt die Kopfzeile nicht mit.
            entries.extend((int(row) + 1, kind, column, finding_text(finding))
                           for column, finding in columns.items())
    return Validation(bool(report.get("valid")), entries)


def finding_text(finding):
    """
    Formuliert einen Befund auf Deutsch, sofern seine Art bekannt ist.

    Parameters:
        finding (dict): Meldung des Validators zu einer Zelle.

    Returns:
        str: Text der Meldung.
    """
    if finding.get("messageCode") == "kbart.errors.illegalVal" and finding.get("args"):
        return f"Wert '{finding['args'][0]}' ist fehlerhaft"
    return finding.get("message", "Unbekannter Befund")
