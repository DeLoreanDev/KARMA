"""Tests der GOKB-Anbindung ohne Netzwerkzugriff."""

import io
import json

import pytest

import gokb


@pytest.fixture(name="requests")
def fake_gokb(monkeypatch):
    """Ersetzt die GOKB durch eine feste Antwort und sammelt die Anfragen."""
    sent = []
    records = [{"id": 62913, "name": "Mohr Siebeck Verlag", "status": "Current"},
               {"id": 1, "name": "Alter Eintrag", "status": "Retired"}]

    def urlopen(url, timeout):
        sent.append((url, timeout))
        return io.BytesIO(json.dumps({"records": records}).encode("utf-8"))

    monkeypatch.setattr(gokb.urllib.request, "urlopen", urlopen)
    return sent


def test_find_providers_returns_the_page_from_the_wiki(requests):
    """UC-09: Zum Verlag wird die Seite mit den Lieferantendaten geliefert."""
    assert gokb.find_providers("Mohr Siebeck") == {
        "Mohr Siebeck Verlag": "https://gokb.org/gokb-ui/provider/62913?tab=information"}
    assert len(requests) == 1


def test_special_characters_are_encoded(requests):
    """Ein & im Verlagsnamen darf die Anfrage nicht zerteilen."""
    gokb.find_providers("Vandenhoeck & Ruprecht")
    assert "q=Vandenhoeck+%26+Ruprecht&max=10" in requests[0][0]


def finding(value):
    """Baut einen Befund im Format der GOKB."""
    return {"message": f"Value '{value}' is not valid!",
            "messageCode": "kbart.errors.illegalVal", "args": [value]}


def test_validate_kbart_sends_the_file_and_reads_the_report(monkeypatch, tmp_path):
    """UC-01: Befunde kommen mit der Zeilennummer der Datei zurück."""
    sent = []
    report = {"valid": False,
              "errors": {"missingColumns": [], "invalidColumns": [], "rows": {
                  "10": {"print_identifier": finding("978-1-530000-00-0")},
                  "2": {"online_identifier": finding("10.0000/abc")}}},
              "warnings": {"missingColumns": ["notes"], "rows": {
                  "3": {"title_id": {"message": "Missing value"}}}}}

    def urlopen(request, timeout):
        sent.append((request, timeout))
        return io.BytesIO(json.dumps({"result": "ERROR", "report": report}).encode("utf-8"))

    monkeypatch.setattr(gokb.urllib.request, "urlopen", urlopen)
    source = tmp_path / "Bücher.tsv"
    source.write_bytes("publication_title\nÜber\n".encode("utf-8"))

    assert gokb.validate_kbart(source) == (False, [
        (3, "Fehler", "online_identifier", "Wert '10.0000/abc' ist fehlerhaft"),
        (11, "Fehler", "print_identifier", "Wert '978-1-530000-00-0' ist fehlerhaft"),
        ("", "Warnung", "notes", "Spalte fehlt"),
        (4, "Warnung", "title_id", "Missing value")])
    assert sent[0][0].full_url == gokb.VALIDATION_URL
    assert source.read_bytes() in sent[0][0].data


def test_answer_without_report_is_an_error(monkeypatch, tmp_path):
    """Eine unerwartete Antwort darf nicht als valide gelten."""
    monkeypatch.setattr(gokb.urllib.request, "urlopen",
                        lambda request, timeout: io.BytesIO(b'{"result": "ERROR"}'))
    source = tmp_path / "kbart.tsv"
    source.write_bytes(b"publication_title\n")
    with pytest.raises(ValueError):
        gokb.validate_kbart(source)
