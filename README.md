# Abgleich mit KBART Datei
Das Programm vergleicht KBART- mit Excel-Dateien anhand der ISBNs (`print_identifier` und `online_identifier`). Mit Beenden des Abgleichs wird eine neue KBART erstellt, welche die Titel aus der Excel-Datei enthält.

Es soll dazu dienen, aus einer großen Anzahl an Titeln in der KBART nur diejenigen auszuwählen, die in der Excel-Tabelle vorhanden sind und sie im KBART-Format bereitzustellen.

Dafür werden alle Spalten der Excel-Datei ausgewertet, die "ISBN" im Namen tragen.

Sollte kein ISBN-Wert einer Excel-Zeile in der KBART vorhanden sein, wird die Zeile mit ihrer Zeilennummer ausgegeben und kann manuell überprüft werden.

Stornierte Titel sollten vor dem Abgleich aus der Excel-Datei entfernt werden, da das Programm gefundene Titel sonst in die neue KBART übernimmt. Es weist nur auf sie hin, wenn der Selektionscode `d` eingetragen ist.

Anwendungsbeispiele sind z.B. die Auswahl von EBS-Titeln, Pick&Choose Titeln oder Einzelkäufe von Bibliotheken

## Oberfläche

Der gesamte Ablauf findet in einem Fenster statt: Dateien auswählen, ISBN-Spalte
bestimmen, Abgleich starten, Ergebnis prüfen, exportieren.

* Mehrere KBART-Dateien lassen sich gemeinsam prüfen. Jede erhält eine Art (Global,
  Withdrawn, Open Access), die KARMA aus dem Dateinamen vorschlägt. Geprüft wird in dieser
  Reihenfolge, jeder Titel kommt nur einmal in die neue KBART. Die Spalte "Quelle" zeigt,
  woher ein Titel stammt; Titel aus Withdrawn oder aus mehreren Listen stehen unter Hinweise.
* Alle Spalten mit "ISBN" im Namen werden automatisch ausgewertet, auch mehrere ISBNs
  in einer Zelle (getrennt durch Semikolon). Eine einzelne Spalte bleibt wählbar,
  darunter erscheinen Beispielwerte zur Kontrolle.
* Vor dem Speichern zeigt das Programm, **was** gefunden wurde: Trefferzahl,
  Anzahl der Titel ohne Entsprechung, Trefferquote und beide Listen als Tabelle.
  Fehlende Titel werden mit ihrer Zeilennummer in der Excel-Datei ausgegeben.
* Der Reiter **Hinweise** nennt Zeilen ohne ISBN ("Prüfen: leere ISBN, Ocu oder bestellt?")
  sowie stornierte und bestellte Titel, erkannt über die Spalte `Selektionscode`
  (`d` = storniert, `a` = bestellt). Der Code ist nicht immer gepflegt, ein fehlender
  Hinweis heißt also nicht, dass alles in Ordnung ist. Entfernt wird dabei nichts.
* Der Reiter **Duplikate** meldet Online-ISBNs, die in der KBART mehrfach vorkommen.
  Solche Zeilen kommen nicht automatisch in die neue KBART, lassen sich aber nach der
  Prüfung per Klick übernehmen, je Online-ISBN höchstens eine. "Fehlerbericht speichern"
  schreibt alle diese Fälle für den Verlag in eine Datei. Mehrfache Print-ISBNs sind
  erlaubt und erscheinen dort nur als Hinweis.
  Ausnahme: Passt eine Ausgabe nur über die Print-ISBN, während eine andere Ausgabe mit
  ihrer Online-ISBN in der Titelliste steht, wird sie ebenfalls erst nach Auswahl übernommen.
* Die Überschriften der Titelliste dürfen unter einem Vorspann stehen, zum Beispiel erst
  in Zeile 7. Gesucht wird in den ersten 30 Zeilen nach einer Überschrift mit "ISBN".
* Der Abgleich läuft in einem Hintergrund-Thread, das Fenster bleibt bedienbar.
* Der Filter für Zeitschriften (`publication_type = Serial`) ist als Option sichtbar
  und abschaltbar.
* **GOKB:** "Verlag öffnen" sucht den Verlag in der GOKB und öffnet seine Seite mit den
  Lieferantendaten im Browser. Vorgeschlagen wird der häufigste Verlag der KBART.
  Übertragen wird nur der Verlagsname.
* **KBART prüfen** schickt die geladenen KBART-Dateien an den Validator der GOKB und zeigt
  Fehler und Warnungen im Reiter "Validator". Fehler müssen korrigiert werden, Warnungen
  können ignoriert werden. Die Titelliste wird nicht übertragen. Bitte nur vollständige
  Verlagslisten prüfen: Eine gefilterte KBART enthält die erworbenen Titel. Die Zeilennummern zählen
  die Kopfzeile mit und sind daher um 1 höher als auf der Webseite der GOKB.
  Zusätzlich markiert KARMA ohne Internetzugriff Test-DOIs (`10.5555/...`) und Nummern mit
  `99.`, die keine DOI sind. Ob eine DOI wirklich existiert, wird nicht geprüft.
* Helles und dunkles Farbschema.

## Aufbau

* `kbart_gui.py`: Oberfläche und Programmstart.
* `kbart_logic.py`: Einlesen, Bereinigen, Abgleichen und Schreiben, ohne Oberflächenbezug.
* `kbart_widgets.py`: Farben und Bausteine der Oberfläche.
* `gokb.py`: Verlagssuche und KBART-Validator der GOKB.
* `tests/`: Automatische Tests der Auswertung.

## Installation

```
pip install -r requirements.txt
python kbart_gui.py
```

Das Programm basiert auf Python und ist auf verschiedenen Systemen wie Windows und Linux ausführbar.
Um es manuell in eine ausführbare Datei umzuwandeln, kann folgender Befehl genutzt werden:

```
pyinstaller --onefile --windowed --hidden-import openpyxl --collect-all customtkinter kbart_gui.py
```

Der Zusatz `--collect-all customtkinter` ist notwendig, weil PyInstaller die
Theme-Dateien des Pakets sonst nicht mit einpackt und die fertige Datei beim Start abbricht.

## Tests

```
pip install pytest
python -m pytest
```

* `tests/test_kbart_logic.py` prüft Bereinigung, Abgleich, Einlesen und Schreiben mit kleinen
  Beispieldaten und läuft überall.
* `tests/test_real_data.py` gleicht die echten Verlagslisten mit den erwarteten Ergebnissen ab.
* `tests/test_attachments.py` prüft die Dateien aus der Rückmeldung zu Version 0.8.7.
* `tests/test_gokb.py` prüft die GOKB-Anbindung ohne Internetzugriff.

Die Tests mit echten Verlagslisten laufen nur, wenn die Dateien in den Ordnern `testdaten/` und
`anhaenge/` liegen. Beide Ordner werden nicht versioniert, ohne sie werden diese Tests übersprungen.

### Testdaten

Die echten Listen liegen im UB-Wiki auf der Seite "Test Cases KARMA" und werden nicht
in dieses öffentliche Repository hochgeladen, weil die Kaufdatei interne Bestandsdaten enthält.
Für die Tests gehören sie mit unveränderten Namen nach `testdaten/`. Die Dateien aus der Rückmeldung zu 0.8.7 (Mohr, utb) liegen in
`anhaenge/` und werden ebenfalls nicht versioniert.

* `Cambridge_einzeltitel_Stand_2026_09_02.xlsx` (Kaufdatei mit 286 Zeilen)
* `Cambridge_einzeltitel_283.xlsx` (dieselbe Datei ohne die Zeilen 116, 147 und 264)
* `CUP_Cambridge_Core_All_Books_2026-09-02.tsv`
* `CUP_Cambridge_Core_-_Withdrawn_Books_2026-09-02.tsv`
* `CUP_Cambridge_Core__All_Books_including_withdrawn_titles_2026-09-02.tsv`
* `BiblioScout_Global_AllBooks.tsv`
* `kbart_gefiltert_nurlaufendegeprüft.tsv`
* `kbart_gefiltert_nurwithdrawngeprüft.tsv`
* `kbart_gefiltert_laufendundwithdrawn.tsv`
