"""
KARMA - KBART Abgleich mit Titellisten.

Das Programm filtert eine KBART-Datei anhand der ISBNs einer Excel-Titelliste.
Übrig bleiben nur die Titel, die in beiden Dateien vorkommen; ISBNs ohne
Entsprechung in der KBART werden separat ausgewiesen.

Die Oberfläche basiert auf CustomTkinter. Die Auswertung läuft in einem
Hintergrund-Thread, damit das Fenster während des Abgleichs bedienbar bleibt.
"""

import os
import queue
import sys
import threading
import tkinter as tk
import webbrowser
import zipfile
from tkinter import filedialog, ttk

import pandas as pd

try:
    import customtkinter as ctk
except ImportError as exc:  # pragma: no cover - nur ohne installierte Abhängigkeit
    sys.stderr.write(
        "Das Paket 'customtkinter' fehlt.\n"
        "Bitte installieren mit:  pip install -r requirements.txt\n"
    )
    raise SystemExit(1) from exc

from gokb import VALIDATOR_URL, find_providers, validate_kbart
from kbart_logic import (
    REQUIRED_KBART_COLUMNS,
    KbartList,
    accept_rows,
    compare_lists,
    find_doi_notes,
    find_isbn_columns,
    guess_kind,
    hit_rate,
    load_kbart,
    load_purchase,
    row_identifiers,
    split_identifiers,
    write_tsv,
)
from kbart_widgets import (
    ACCENT,
    ACCENT_HOVER,
    BORDER,
    ERROR_COLOR,
    OK_COLOR,
    PAD,
    SURFACE,
    SURFACE_SOFT,
    TEXT_DIM,
    WARN_COLOR,
    FileCard,
    KbartCard,
    StatTile,
)


# --------------------------------------------------------------------------
# Erscheinungsbild
# --------------------------------------------------------------------------

APP_NAME = "KARMA"
APP_SUBTITLE = "KBART-Abgleich mit Titellisten"

# Ab dieser Zeilenzahl wird die Vorschau gekürzt; der Export bleibt vollständig.
PREVIEW_LIMIT = 500

# Breite der Tabellenspalten in Pixeln; alle übrigen erhalten 240.
COLUMN_WIDTHS = {"Auswahl": 75, "Zeile": 60, "Typ": 90, "Quelle": 90, "Online-ISBN": 130,
                 "Print-ISBN": 130, "Hinweis": 440, "Meldung": 340,
                 "Art": 80, "Spalte": 200, "Befund": 400}


# --------------------------------------------------------------------------
# Anzeigehilfen
# --------------------------------------------------------------------------

def format_number(value):
    """
    Formatiert eine Zahl mit Punkt als Tausendertrennzeichen.

    Parameters:
        value (int): Zu formatierende Zahl.

    Returns:
        str: Zahl als Text, zum Beispiel "3.482".
    """
    return f"{value:,}".replace(",", ".")


def display_value(value):
    """Formatiert leere Tabellenwerte als gut lesbaren Platzhalter."""
    if pd.isna(value) or value == "":
        return "-"
    return str(value)


def human_size(path):
    """
    Gibt die Dateigröße in einer lesbaren Einheit zurück.

    Parameters:
        path (str): Pfad zur Datei.

    Returns:
        str: Größe als Text, zum Beispiel "1,8 MB".
    """
    try:
        size = os.path.getsize(path)
    except OSError:
        return "unbekannt"
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}".replace(".", ",")
        size /= 1024
    return f"{size:.0f} GB"


# --------------------------------------------------------------------------
# Oberfläche
# --------------------------------------------------------------------------

class KarmaApp(ctk.CTk):
    """Hauptfenster der Anwendung."""

    # pylint: disable=too-many-instance-attributes,too-many-ancestors

    def __init__(self):
        """Baut das Fenster und initialisiert den Zustand."""
        super().__init__()
        self.title(f"{APP_NAME} \u2013 {APP_SUBTITLE}")
        # Mittig platzieren, sonst können die Speichern-Knöpfe unter dem Bildschirmrand liegen.
        hoehe = max(660, min(900, self.winfo_screenheight() - 120))
        links = max(0, (self.winfo_screenwidth() - 1160) // 2)
        oben = max(0, (self.winfo_screenheight() - hoehe - 80) // 2)
        self.geometry(f"1160x{hoehe}+{links}+{oben}")
        self.minsize(1060, 660)

        self.kbarts = {}
        self.purchase_path = None
        self.purchase_df = None
        self.result = None
        self.result_df = None
        self.missing_df = None
        self.accepted = set()
        self.duplicate_labels = {}
        self.providers = {}
        self.suggested_publisher = ""
        self.isbn_columns = []
        self.all_columns_label = ""
        self.events = queue.Queue()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(4, weight=1)

        self._build_header()
        self._build_files()
        self._build_gokb(self._build_options())
        self._build_action()
        self._build_results()
        self._build_status()

        self._style_treeviews()
        self.after(120, self._poll_events)

    # -- Aufbau ------------------------------------------------------------

    def _build_header(self):
        """Erzeugt die Kopfzeile mit Titel und Umschalter für das Farbschema."""
        header = ctk.CTkFrame(self, fg_color=SURFACE, corner_radius=0, height=64)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(1, weight=1)
        header.grid_propagate(False)

        ctk.CTkLabel(header, text=APP_NAME,
                     font=ctk.CTkFont(size=20, weight="bold"),
                     text_color=ACCENT).grid(row=0, column=0, padx=(PAD + 4, 8), pady=14)
        ctk.CTkLabel(header, text=APP_SUBTITLE, text_color=TEXT_DIM,
                     font=ctk.CTkFont(size=12)).grid(row=0, column=1, sticky="w")

        self.mode_switch = ctk.CTkSwitch(header, text="Dunkel", width=48,
                                         command=self._toggle_mode,
                                         progress_color=ACCENT,
                                         font=ctk.CTkFont(size=11))
        self.mode_switch.grid(row=0, column=2, padx=PAD)

    def _build_files(self):
        """Erzeugt die beiden Dateikarten."""
        row = ctk.CTkFrame(self, fg_color="transparent")
        row.grid(row=1, column=0, sticky="ew", padx=PAD, pady=(PAD, 0))
        row.grid_columnconfigure((0, 1), weight=1, uniform="files")

        self.kbart_card = KbartCard(
            row, self._choose_kbart, self._change_kind, self._remove_kbart)
        self.kbart_card.grid(row=0, column=0, sticky="nsew", padx=(0, 7))

        self.purchase_card = FileCard(
            row, "2 \u00b7 Titelliste",
            "Excel-Datei mit den erworbenen Titeln (.xlsx)",
            self._choose_purchase)
        self.purchase_card.grid(row=0, column=1, sticky="nsew", padx=(7, 0))

    def _build_options(self):
        """
        Erzeugt die Spaltenauswahl und die Zusatzoptionen.

        Returns:
            ctk.CTkFrame: Rahmen der Optionen.
        """
        box = ctk.CTkFrame(self, fg_color=SURFACE, border_width=1,
                           border_color=BORDER, corner_radius=6)
        box.grid(row=2, column=0, sticky="ew", padx=PAD, pady=PAD)
        box.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(box, text="3 \u00b7 ISBN-Spalten der Titelliste", anchor="w",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
                         row=0, column=0, columnspan=2, sticky="ew",
                         padx=PAD, pady=(PAD, 8))

        self.column_menu = ctk.CTkOptionMenu(
            box, values=["Erst Titelliste wählen"], width=260,
            command=self._on_column_change, state="disabled",
            fg_color=ACCENT, button_color=ACCENT_HOVER, button_hover_color=ACCENT)
        self.column_menu.grid(row=1, column=0, sticky="w", padx=PAD)

        self.preview_label = ctk.CTkLabel(
            box, text="Die Spalten werden nach dem Laden der Datei angeboten.",
            anchor="w", text_color=TEXT_DIM, font=ctk.CTkFont(size=11))
        self.preview_label.grid(row=1, column=1, sticky="w", padx=(PAD, PAD))

        self.serial_check = ctk.CTkCheckBox(
            box, text="Zeitschriften (publication_type = Serial) vor dem Abgleich entfernen",
            font=ctk.CTkFont(size=12), fg_color=ACCENT, hover_color=ACCENT_HOVER)
        self.serial_check.select()
        self.serial_check.grid(row=2, column=0, columnspan=2, sticky="w",
                               padx=PAD, pady=(12, PAD))
        return box

    def _build_gokb(self, box):
        """
        Erzeugt die Verlagssuche und den Knopf für den Validator der GOKB.

        Parameters:
            box (ctk.CTkFrame): Rahmen der Optionen.
        """
        zeile = ctk.CTkFrame(box, fg_color="transparent")
        zeile.grid(row=2, column=1, sticky="e", padx=PAD, pady=(12, PAD))
        ctk.CTkLabel(zeile, text="GOKB:", text_color=TEXT_DIM,
                     font=ctk.CTkFont(size=12)).pack(side="left", padx=(0, 6))
        self.provider_box = ctk.CTkComboBox(zeile, values=[], width=210, height=28,
                                            command=self._open_provider)
        self.provider_box.set("")
        self.provider_box.pack(side="left")
        self.provider_button = ctk.CTkButton(
            zeile, text="Verlag öffnen", width=110, height=28, command=self._open_provider,
            fg_color=ACCENT, hover_color=ACCENT_HOVER)
        self.provider_button.pack(side="left", padx=6)
        self.validate_button = ctk.CTkButton(
            zeile, text="KBART prüfen", width=110, height=28, command=self._start_validation,
            fg_color="transparent", border_width=1, border_color=ACCENT,
            text_color=ACCENT, hover_color=SURFACE_SOFT)
        self.validate_button.pack(side="left")

    def _build_action(self):
        """Erzeugt die Schaltfläche zum Start und den Fortschrittsbalken."""
        action_row = ctk.CTkFrame(self, fg_color="transparent")
        action_row.grid(row=3, column=0, sticky="ew", padx=PAD)
        action_row.grid_columnconfigure(1, weight=1)

        self.start_button = ctk.CTkButton(
            action_row, text="Abgleich starten", width=170, height=38,
            state="disabled", command=self._start_compare,
            fg_color=ACCENT, hover_color=ACCENT_HOVER,
            font=ctk.CTkFont(size=13, weight="bold"))
        self.start_button.grid(row=0, column=0, sticky="w")

        self.progress = ctk.CTkProgressBar(action_row, height=5, progress_color=ACCENT)
        self.progress.grid(row=0, column=1, sticky="ew", padx=PAD)
        self.progress.set(0)

    def _build_results(self):
        """Erzeugt den Ergebnisbereich mit Kennzahlen, Tabellen und Export."""
        area = ctk.CTkFrame(self, fg_color="transparent")
        area.grid(row=4, column=0, sticky="nsew", padx=PAD, pady=PAD)
        area.grid_columnconfigure(0, weight=1)
        area.grid_rowconfigure(1, weight=1)

        tiles = ctk.CTkFrame(area, fg_color="transparent")
        tiles.grid(row=0, column=0, sticky="ew", pady=(0, PAD))
        tiles.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="tiles")

        self.tile_hits = StatTile(tiles, "Titel in der neuen KBART", OK_COLOR)
        self.tile_hits.grid(row=0, column=0, sticky="ew", padx=(0, 7))
        self.tile_missing = StatTile(tiles, "Titel der Liste ohne Treffer", WARN_COLOR)
        self.tile_missing.grid(row=0, column=1, sticky="ew", padx=7)
        self.tile_rate = StatTile(tiles, "Trefferquote der Titelliste")
        self.tile_rate.grid(row=0, column=2, sticky="ew", padx=7)
        self.tile_notes = StatTile(tiles, "Hinweise zur Titelliste", WARN_COLOR)
        self.tile_notes.grid(row=0, column=3, sticky="ew", padx=(7, 0))

        self.tabs = ctk.CTkTabview(area, fg_color=SURFACE, corner_radius=6,
                                   segmented_button_selected_color=ACCENT,
                                   segmented_button_selected_hover_color=ACCENT_HOVER)
        self.tabs.grid(row=1, column=0, sticky="nsew")
        self.tabs.add("Gefundene Titel")
        self.tabs.add("Fehlende ISBN")
        self.tabs.add("Hinweise")
        self.tabs.add("Duplikate")
        self.tabs.add("Validator")

        self.hits_tree = self._make_tree(self.tabs.tab("Gefundene Titel"),
                                         ("Titel", "Print-ISBN", "Online-ISBN", "Typ", "Quelle"))
        self.missing_tree = self._make_tree(self.tabs.tab("Fehlende ISBN"),
                                            ("Zeile", "ISBN aus der Titelliste"))
        self.notes_tree = self._make_tree(self.tabs.tab("Hinweise"),
                                          ("Zeile", "Titel", "Hinweis"))

        ctk.CTkLabel(
            self.tabs.tab("Duplikate"), anchor="w", text_color=TEXT_DIM,
            text="Zeilen mit \u2610 wurden nicht übernommen. Nach der Prüfung anklicken, "
                 "um sie in die neue KBART aufzunehmen.",
            font=ctk.CTkFont(size=11)).pack(fill="x", padx=4)
        self.duplicates_tree = self._make_tree(
            self.tabs.tab("Duplikate"),
            ("Auswahl", "Quelle", "Zeile", "Titel", "Online-ISBN", "Print-ISBN", "Meldung"))
        self.duplicates_tree.bind("<ButtonRelease-1>", self._on_duplicate_click)
        self.validation_tree = self._make_tree(
            self.tabs.tab("Validator"), ("Datei", "Zeile", "Art", "Spalte", "Befund"))

        exports = ctk.CTkFrame(area, fg_color="transparent")
        exports.grid(row=2, column=0, sticky="ew", pady=(PAD, 0))

        self.export_kbart_button = ctk.CTkButton(
            exports, text="Neue KBART speichern", width=190, height=34,
            state="disabled", command=self._export_kbart,
            fg_color=ACCENT, hover_color=ACCENT_HOVER)
        self.export_kbart_button.pack(side="left")

        self.export_missing_button = ctk.CTkButton(
            exports, text="Fehlende ISBN speichern", width=190, height=34,
            state="disabled", command=self._export_missing,
            fg_color="transparent", border_width=1, border_color=ACCENT,
            text_color=ACCENT, hover_color=SURFACE_SOFT)
        self.export_missing_button.pack(side="left", padx=8)

        self.export_report_button = ctk.CTkButton(
            exports, text="Fehlerbericht speichern", width=190, height=34,
            state="disabled", command=self._export_report,
            fg_color="transparent", border_width=1, border_color=ACCENT,
            text_color=ACCENT, hover_color=SURFACE_SOFT)
        self.export_report_button.pack(side="left")

    def _build_status(self):
        """Erzeugt die Statuszeile am unteren Fensterrand."""
        self.status = ctk.CTkLabel(self, text="Bereit. Bitte beide Dateien wählen.",
                                   anchor="w", text_color=TEXT_DIM,
                                   font=ctk.CTkFont(size=11))
        self.status.grid(row=5, column=0, sticky="ew", padx=PAD + 2, pady=(0, 8))

    def _make_tree(self, parent, columns):
        """
        Legt eine Tabelle mit Bildlaufleiste an.

        Parameters:
            parent: Übergeordnetes Widget.
            columns (tuple): Spaltenüberschriften.

        Returns:
            ttk.Treeview: Die erzeugte Tabelle.
        """
        wrap = tk.Frame(parent, highlightthickness=0, bd=0)
        wrap.pack(fill="both", expand=True, padx=2, pady=2)

        tree = ttk.Treeview(wrap, columns=columns, show="headings",
                            selectmode="browse", style="Karma.Treeview")
        for name in columns:
            tree.heading(name, text=name)
            tree.column(name, width=COLUMN_WIDTHS.get(name, 240), anchor="w", stretch=True)

        scroll = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        return tree

    def _style_treeviews(self):
        """Passt das Aussehen der ttk-Tabellen an das Farbschema an."""
        dark = ctk.get_appearance_mode() == "Dark"
        bg = "#232a2e" if dark else "#ffffff"
        fg = "#e6ecef" if dark else "#1c242b"
        head_bg = "#1c2226" if dark else "#f1f4f6"
        sel = "#2b93a8" if dark else "#0f6a7d"

        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Karma.Treeview", background=bg, fieldbackground=bg,
                        foreground=fg, rowheight=27, borderwidth=0,
                        font=("TkDefaultFont", 10))
        style.configure("Karma.Treeview.Heading", background=head_bg, foreground=fg,
                        relief="flat", font=("TkDefaultFont", 9, "bold"), padding=6)
        style.map("Karma.Treeview.Heading", background=[("active", head_bg)])
        style.map("Karma.Treeview", background=[("selected", sel)],
                  foreground=[("selected", "#ffffff")])

    # -- Interaktion -------------------------------------------------------

    def _toggle_mode(self):
        """Wechselt zwischen hellem und dunklem Farbschema."""
        ctk.set_appearance_mode("Dark" if self.mode_switch.get() else "Light")
        self._style_treeviews()

    def _set_status(self, text, color=None):
        """
        Aktualisiert die Statuszeile.

        Parameters:
            text (str): Anzuzeigender Text.
            color: Farbpaar oder None für die gedämpfte Standardfarbe.
        """
        self.status.configure(text=text, text_color=color or TEXT_DIM)

    def _choose_kbart(self):
        """Lädt eine oder mehrere KBART-Dateien und prüft ihre Pflichtspalten."""
        pfade = filedialog.askopenfilenames(
            title="KBART-Dateien wählen",
            filetypes=[("KBART / Tab-getrennt", "*.txt *.tsv *.csv"), ("Alle Dateien", "*.*")])
        if not pfade:
            return
        fehler = []
        for pfad in pfade:
            name = os.path.basename(pfad)
            try:
                frame = load_kbart(pfad)
            except (OSError, UnicodeDecodeError, pd.errors.ParserError,
                    pd.errors.EmptyDataError) as error:
                fehler.append(f"{name} konnte nicht gelesen werden ({error})")
                continue
            fehlend = [c for c in REQUIRED_KBART_COLUMNS if c not in frame.columns]
            if fehlend:
                fehler.append(f"{name}: Pflichtspalte fehlt ({', '.join(fehlend)})")
                continue
            art = self.kbarts[pfad].kind if pfad in self.kbarts else guess_kind(name)
            self.kbarts[pfad] = KbartList(art, name, frame)

        self._set_status("KBART-Dateien geladen. Bitte die Art der Listen prüfen.")
        self._refresh_kbarts()
        if fehler:
            self._set_status("Nicht geladen: " + "; ".join(fehler), ERROR_COLOR)

    def _change_kind(self, pfad, art):
        """
        Ändert die Art einer KBART-Datei.

        Parameters:
            pfad (str): Pfad der Datei.
            art (str): Eintrag aus LIST_KINDS.
        """
        self.kbarts[pfad] = self.kbarts[pfad]._replace(kind=art)

    def _remove_kbart(self, pfad):
        """
        Entfernt eine KBART-Datei aus dem Abgleich.

        Parameters:
            pfad (str): Pfad der Datei.
        """
        del self.kbarts[pfad]
        self._set_status("KBART-Datei entfernt.")
        self._refresh_kbarts()

    def _refresh_kbarts(self):
        """Aktualisiert die Dateiliste und die Startschaltfläche."""
        self.kbart_card.show_files(self.kbarts)
        self._suggest_publisher()
        self._refresh_start_state()

    def _suggest_publisher(self):
        """Schlägt den häufigsten Verlag der ersten KBART vor, ohne Eingaben zu ersetzen."""
        if self.provider_box.get().strip() != self.suggested_publisher:
            return
        verlag = ""
        for entry in self.kbarts.values():
            if "publisher_name" in entry.frame.columns:
                verlag = entry.frame["publisher_name"].str.strip().mode().get(0, "")
                break
        self.suggested_publisher = verlag
        self.provider_box.set(verlag)

    # -- GOKB --------------------------------------------------------------

    def _open_provider(self, _choice=None):
        """
        Öffnet die GOKB-Seite des Verlags oder sucht ihn zuerst.

        Parameters:
            _choice (str): Gewählter Listeneintrag; gelesen wird das Eingabefeld.
        """
        name = self.provider_box.get().strip()
        if name in self.providers:
            webbrowser.open(self.providers[name])
            self._set_status(f"GOKB-Seite geöffnet: {name}")
            return
        if not name:
            self._set_status("Bitte einen Verlagsnamen eingeben.", WARN_COLOR)
            return
        self.provider_button.configure(state="disabled")
        self._set_status(f"Suche \u201e{name}\u201c in der GOKB \u2026")
        threading.Thread(target=self._provider_worker, args=(name,), daemon=True).start()

    def _start_validation(self):
        """Prüft alle geladenen KBART-Dateien mit dem Validator der GOKB."""
        if not self.kbarts:
            self._set_status("Bitte zuerst eine KBART-Datei hinzufügen.", WARN_COLOR)
            return
        self.validate_button.configure(state="disabled", text="Prüfung läuft")
        self._set_status("Die GOKB prüft die KBART-Dateien. Bei großen Dateien dauert "
                         "das mehrere Minuten \u2026")
        threading.Thread(target=self._validation_worker, args=(dict(self.kbarts),),
                         daemon=True).start()

    def _validation_worker(self, kbarts):
        """
        Prüft KBART-Dateien nacheinander und meldet die Ergebnisse über die Queue.

        Parameters:
            kbarts (dict): KbartList je Dateipfad.
        """
        ergebnisse = []
        for pfad, entry in kbarts.items():
            pruefung, fehler = None, ""
            try:
                pruefung = validate_kbart(pfad)
            # Jeder Fehler muss die Oberfläche erreichen, sonst bleibt der Knopf gesperrt.
            except Exception as error:  # pylint: disable=broad-exception-caught
                fehler = f"{type(error).__name__}: {error}"
            ergebnisse.append((entry.name, pruefung, fehler, find_doi_notes(entry.frame)))
        self.events.put(("validated", ergebnisse))

    def _show_validation(self, ergebnisse):
        """
        Zeigt die Befunde des Validators und auffällige DOIs an.

        Parameters:
            ergebnisse (list): Dateiname, Validation oder None, Fehlertext und
                DOI-Hinweise je Datei.
        """
        self.validate_button.configure(state="normal", text="KBART prüfen")
        self.validation_tree.delete(*self.validation_tree.get_children())
        texte = []
        for name, pruefung, fehler, hinweise in ergebnisse:
            befunde = pruefung.entries if pruefung else []
            for eintrag in befunde[:PREVIEW_LIMIT] + hinweise[:PREVIEW_LIMIT]:
                self.validation_tree.insert("", "end", values=(name, *eintrag))
            if pruefung is None:
                text = f"Prüfung nicht möglich ({fehler}), alternativ {VALIDATOR_URL}"
            elif pruefung.valid:
                text = "valide"
            else:
                anzahl = sum(art == "Fehler" for _, art, _, _ in befunde)
                text = f"nicht valide, {format_number(anzahl)} Fehler"
            if hinweise:
                text += f", auffällige DOIs: {format_number(len(hinweise))}"
            if max(len(befunde), len(hinweise)) > PREVIEW_LIMIT:
                text += f" (je Art werden höchstens {PREVIEW_LIMIT} Befunde angezeigt)"
            texte.append(f"{name}: {text}")
        self.tabs.set("Validator")
        unauffaellig = all(pruefung and pruefung.valid and not hinweise
                           for _, pruefung, _, hinweise in ergebnisse)
        self._set_status(" \u00b7 ".join(texte), OK_COLOR if unauffaellig else WARN_COLOR)

    def _provider_worker(self, name):
        """
        Sucht einen Verlag in der GOKB und meldet das Ergebnis über die Queue.

        Parameters:
            name (str): Gesuchter Verlag.
        """
        try:
            self.events.put(("providers", find_providers(name)))
        # Jeder Fehler muss die Oberfläche erreichen, sonst bleibt der Knopf gesperrt.
        except Exception as error:  # pylint: disable=broad-exception-caught
            self.events.put(("provider_error", f"{type(error).__name__}: {error}"))

    def _show_providers(self, providers):
        """
        Öffnet einen eindeutigen Treffer oder bietet mehrere zur Auswahl an.

        Parameters:
            providers (dict): Adresse der GOKB-Seite je Anbietername.
        """
        self.provider_button.configure(state="normal")
        self.providers = providers
        self.provider_box.configure(values=list(providers))
        if len(providers) == 1:
            self.suggested_publisher = next(iter(providers))
            self.provider_box.set(self.suggested_publisher)
            self._open_provider()
        elif providers:
            self._set_status(f"{len(providers)} Verlage in der GOKB gefunden. "
                             "Bitte in der Liste neben GOKB auswählen.")
        else:
            self._set_status("Kein passender Verlag in der GOKB gefunden.", WARN_COLOR)

    def _choose_purchase(self):
        """Wählt die Titelliste aus und füllt die Spaltenauswahl."""
        path = filedialog.askopenfilename(
            title="Titelliste wählen",
            filetypes=[("Excel-Dateien", "*.xlsx *.xlsm"), ("Alle Dateien", "*.*")])
        if not path:
            return
        try:
            frame = load_purchase(path)
        except (OSError, ValueError, KeyError, ImportError, zipfile.BadZipFile) as error:
            self.purchase_card.set_file(os.path.basename(path),
                                        f"Konnte nicht gelesen werden: {error}", ok=False)
            self._set_status("Die Titelliste konnte nicht geladen werden.", ERROR_COLOR)
            self.purchase_df = None
            self._refresh_start_state()
            return

        if frame.empty or frame.columns.empty:
            self.purchase_card.set_file(os.path.basename(path),
                                        "Die Datei enthält keine Daten.", ok=False)
            self.purchase_df = None
            self._refresh_start_state()
            return

        self.purchase_path = path
        self.purchase_df = frame
        self.purchase_card.set_file(
            os.path.basename(path),
            f"{format_number(len(frame))} Zeilen \u00b7 {len(frame.columns)} Spalten "
            f"\u00b7 {human_size(path)} \u00b7 Überschriften in Zeile {frame.index[0] + 1}")

        spalten = list(frame.columns)
        self.isbn_columns = find_isbn_columns(spalten)
        self.all_columns_label = f"Alle ISBN-Spalten ({len(self.isbn_columns)})"
        auswahl = [self.all_columns_label] + spalten if self.isbn_columns else spalten
        self.column_menu.configure(values=auswahl, state="normal")
        self.column_menu.set(auswahl[0])
        self._on_column_change(auswahl[0])
        self._set_status("Titelliste geladen. Bitte ISBN-Spalten prüfen.")
        self._refresh_start_state()

    def _selected_columns(self):
        """
        Ermittelt die Spalten, die zur aktuellen Auswahl gehören.

        Returns:
            list: Auszuwertende Spalten der Titelliste.
        """
        auswahl = self.column_menu.get()
        return self.isbn_columns if auswahl == self.all_columns_label else [auswahl]

    def _on_column_change(self, _choice):
        """
        Zeigt Beispielwerte der gewählten Spalten an.

        Parameters:
            _choice (str): Gewählter Menüeintrag.
        """
        if self.purchase_df is None:
            return
        zeilen = row_identifiers(self.purchase_df, self._selected_columns())
        werte = [isbn for zeile in zeilen for isbn in zeile][:3]
        if werte:
            self.preview_label.configure(
                text="Beispiele: " + ", ".join(werte), text_color=TEXT_DIM)
        else:
            self.preview_label.configure(
                text="In dieser Spalte stehen keine auswertbaren ISBN.",
                text_color=WARN_COLOR)

    def _refresh_start_state(self):
        """Aktiviert die Startschaltfläche, sobald beide Dateien geladen sind."""
        bereit = bool(self.kbarts) and self.purchase_df is not None
        self.start_button.configure(state="normal" if bereit else "disabled")
        if bereit:
            self._set_status("Bereit für den Abgleich.")

    # -- Abgleich ----------------------------------------------------------

    def _start_compare(self):
        """Startet den Abgleich in einem Hintergrund-Thread."""
        self.start_button.configure(state="disabled", text="Abgleich läuft \u2026")
        self.export_kbart_button.configure(state="disabled")
        self.export_missing_button.configure(state="disabled")
        self.export_report_button.configure(state="disabled")
        self.progress.configure(mode="indeterminate")
        self.progress.start()
        self._set_status("Die Dateien werden verglichen \u2026")

        columns = self._selected_columns()
        drop_serials = bool(self.serial_check.get())

        thread = threading.Thread(target=self._worker,
                                  args=(list(self.kbarts.values()), columns, drop_serials),
                                  daemon=True)
        thread.start()

    def _worker(self, kbarts, columns, drop_serials):
        """
        Fuehrt den Abgleich aus und meldet das Ergebnis über die Queue.

        Parameters:
            kbarts (list): KBART-Dateien als KbartList.
            columns (list): Auszuwertende ISBN-Spalten.
            drop_serials (bool): Zeitschriften entfernen.
        """
        try:
            ergebnis = compare_lists(kbarts, self.purchase_df, columns, drop_serials)
            self.events.put(("done", ergebnis))
        # Jeder Fehler muss die Oberfläche erreichen, sonst bleibt sie im Wartezustand.
        except Exception as error:  # pylint: disable=broad-exception-caught
            self.events.put(("error", f"{type(error).__name__}: {error}"))

    def _poll_events(self):
        """Holt Meldungen aus dem Hintergrund-Thread und aktualisiert die Oberfläche."""
        try:
            while True:
                art, nutzlast = self.events.get_nowait()
                if art == "done":
                    self._show_results(nutzlast)
                elif art == "providers":
                    self._show_providers(nutzlast)
                elif art == "validated":
                    self._show_validation(nutzlast)
                elif art == "provider_error":
                    self.provider_button.configure(state="normal")
                    self._set_status(f"GOKB nicht erreichbar: {nutzlast}", ERROR_COLOR)
                elif art == "error":
                    self.progress.stop()
                    self.progress.configure(mode="determinate")
                    self.progress.set(0)
                    self.start_button.configure(state="normal", text="Abgleich starten")
                    self._set_status(f"Abbruch: {nutzlast}", ERROR_COLOR)
        except queue.Empty:
            pass
        self.after(120, self._poll_events)

    def _show_results(self, ergebnis):
        """
        Stellt das Ergebnis in Kennzahlen und Tabellen dar.

        Parameters:
            ergebnis (CompareResult): Ergebnis des Abgleichs.
        """
        treffer = ergebnis.filtered
        fehlend = ergebnis.missing
        hinweise = ergebnis.notes

        self.progress.stop()
        self.progress.configure(mode="determinate")
        self.progress.set(1)
        self.start_button.configure(state="normal", text="Abgleich starten")

        self.result = ergebnis
        self.missing_df = fehlend
        self.accepted = set()

        self.tile_notes.set_value(format_number(len(hinweise)))
        self.tile_missing.set_value(format_number(len(fehlend)))
        self.tile_rate.set_value(f"{hit_rate(ergebnis):.1f} %".replace(".", ","))

        self._show_hits()
        self._show_duplicates()

        self.missing_tree.delete(*self.missing_tree.get_children())
        for zeile in fehlend.head(PREVIEW_LIMIT).itertuples(index=False):
            self.missing_tree.insert("", "end", values=tuple(zeile))

        self.notes_tree.delete(*self.notes_tree.get_children())
        for zeile in hinweise.head(PREVIEW_LIMIT).itertuples(index=False):
            self.notes_tree.insert("", "end", values=tuple(zeile))

        self.export_missing_button.configure(state="normal" if len(fehlend) else "disabled")
        self.export_report_button.configure(
            state="disabled" if ergebnis.duplicates.empty else "normal")

        hinweis = " Alle Titel der Kaufdatei sind vorhanden." if ergebnis.all_found else ""
        if len(ergebnis.held_back):
            hinweis += (" Wegen doppelter ISBN nicht übernommene Zeilen: "
                       f"{format_number(len(ergebnis.held_back))}, siehe Duplikate.")
        if len(hinweise):
            hinweis += f" Hinweise zur Titelliste: {format_number(len(hinweise))}."
        if max(len(treffer), len(fehlend), len(hinweise)) > PREVIEW_LIMIT:
            hinweis += (f" Die Vorschau zeigt die ersten {PREVIEW_LIMIT} Zeilen, "
                        "der Export enthält alle.")
        self._set_status(
            f"Abgleich abgeschlossen \u00b7 {len(treffer.columns)} KBART-Spalten übernommen."
            + hinweis, WARN_COLOR if len(ergebnis.held_back) else OK_COLOR)

    def _show_hits(self):
        """Zeigt die Treffer einschließlich der von Hand übernommenen Zeilen."""
        self.result_df = accept_rows(self.result, self.accepted)
        self.tile_hits.set_value(format_number(len(self.result_df)))
        self.export_kbart_button.configure(
            state="normal" if len(self.result_df) else "disabled")

        self.hits_tree.delete(*self.hits_tree.get_children())
        for label, zeile in self.result_df.head(PREVIEW_LIMIT).iterrows():
            self.hits_tree.insert("", "end", values=(
                display_value(zeile.get("publication_title", "")),
                display_value(zeile.get("print_identifier", "")),
                display_value(zeile.get("online_identifier", "")),
                display_value(zeile.get("publication_type", "")),
                self.result.sources[label],
            ))

    def _show_duplicates(self):
        """Zeigt zuerst die auswählbaren Zeilen, dann weitere Fehler und Hinweise."""
        meldungen = pd.concat([self.result.duplicates, self.result.print_notes])
        auswahl = meldungen.index.isin(self.result.held_back.index)
        tabelle = pd.concat([meldungen[auswahl], meldungen[~auswahl].head(PREVIEW_LIMIT)])

        self.duplicates_tree.delete(*self.duplicates_tree.get_children())
        self.duplicate_labels = {}
        for position, zeile in enumerate(tabelle.itertuples()):
            marke = ""
            if position < auswahl.sum():
                marke = "\u2611" if zeile.Index in self.accepted else "\u2610"
            eintrag = self.duplicates_tree.insert("", "end", values=(
                marke, zeile.Quelle, zeile.Zeilennummer_KBART,
                display_value(zeile.publication_title),
                display_value(zeile.online_identifier), display_value(zeile.print_identifier),
                zeile.Meldung))
            if marke:
                self.duplicate_labels[eintrag] = zeile.Index

    def _on_duplicate_click(self, event):
        """
        Übernimmt die angeklickte Zeile oder nimmt sie wieder heraus.

        Parameters:
            event (tk.Event): Mausklick in der Tabelle.
        """
        eintrag = self.duplicates_tree.identify_row(event.y)
        if eintrag in self.duplicate_labels:
            self._toggle_accepted(self.duplicate_labels[eintrag])

    def _toggle_accepted(self, label):
        """
        Schaltet eine zurückgehaltene Zeile um.

        Je online_identifier bleibt höchstens eine Zeile ausgewählt, damit die
        neue KBART keine Dopplung enthält.

        Parameters:
            label (int): Indexwert der KBART-Zeile.
        """
        if label in self.accepted:
            self.accepted.remove(label)
        else:
            online = self.result.held_back["online_identifier"]
            werte = split_identifiers(online[label])
            self.accepted = {andere for andere in self.accepted
                             if set(werte).isdisjoint(split_identifiers(online[andere]))}
            self.accepted.add(label)
        self._show_hits()
        ausschnitt = self.duplicates_tree.yview()[0]
        self._show_duplicates()
        self.duplicates_tree.yview_moveto(ausschnitt)

    # -- Export ------------------------------------------------------------

    def _export_kbart(self):
        """Speichert die gefilterte KBART-Datei."""
        if self.result_df is None or self.result_df.empty:
            return
        pfad = filedialog.asksaveasfilename(
            defaultextension=".tsv", filetypes=[("KBART / TSV", "*.tsv")],
            initialfile="kbart_gefiltert.tsv",
            title="Neue KBART-Datei speichern")
        if not pfad:
            return
        try:
            write_tsv(self.result_df, pfad)
        except OSError as error:
            self._set_status(f"Speichern fehlgeschlagen: {error}", ERROR_COLOR)
            return
        self._set_status(f"Gespeichert: {pfad}", OK_COLOR)

    def _export_missing(self):
        """Speichert die Zeilen der Titelliste ohne Treffer."""
        if self.missing_df is None or self.missing_df.empty:
            return
        pfad = filedialog.asksaveasfilename(
            defaultextension=".tsv", filetypes=[("TSV", "*.tsv")],
            initialfile="fehlende_ISBNS.tsv",
            title="Fehlende ISBN speichern")
        if not pfad:
            return
        try:
            write_tsv(self.missing_df, pfad)
        except OSError as error:
            self._set_status(f"Speichern fehlgeschlagen: {error}", ERROR_COLOR)
            return
        self._set_status(f"Gespeichert: {pfad}", OK_COLOR)

    def _export_report(self):
        """Speichert alle mehrfach vergebenen Online-ISBNs für den Verlag."""
        if self.result is None or self.result.duplicates.empty:
            return
        pfad = filedialog.asksaveasfilename(
            defaultextension=".tsv", filetypes=[("TSV", "*.tsv")],
            initialfile="fehlerbericht_verlag.tsv",
            title="Fehlerbericht speichern")
        if not pfad:
            return
        try:
            write_tsv(self.result.duplicates, pfad)
        except OSError as error:
            self._set_status(f"Speichern fehlgeschlagen: {error}", ERROR_COLOR)
            return
        self._set_status(f"Gespeichert: {pfad}", OK_COLOR)


def main():
    """Startet die Anwendung."""
    ctk.set_appearance_mode("Light")
    ctk.set_default_color_theme("blue")
    app = KarmaApp()
    app.mainloop()


if __name__ == "__main__":
    main()
