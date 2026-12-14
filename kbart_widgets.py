"""
KARMA - Farben und wiederverwendbare Bausteine der Oberfläche.
"""

import customtkinter as ctk

from kbart_logic import LIST_KINDS


# Farbpaare jeweils als (heller Modus, dunkler Modus)
ACCENT = ("#0f6a7d", "#2b93a8")
ACCENT_HOVER = ("#0b5361", "#3aa9be")
SURFACE = ("#ffffff", "#232a2e")
SURFACE_SOFT = ("#f1f4f6", "#1c2226")
BORDER = ("#dde3e7", "#333c42")
TEXT_DIM = ("#66757e", "#93a1a8")
OK_COLOR = ("#2c6e3f", "#5fb87c")
WARN_COLOR = ("#9a5b12", "#e0a458")
ERROR_COLOR = ("#a52a2a", "#e57373")

PAD = 14


class FileCard(ctk.CTkFrame):
    """Auswahlkarte für eine Eingabedatei mit Namen, Kennzahlen und Button."""

    # pylint: disable=too-many-ancestors

    def __init__(self, master, title, hint, command):
        """
        Erzeugt die Karte.

        Parameters:
            master: Übergeordnetes Widget.
            title (str): Überschrift der Karte.
            hint (str): Erklärender Text unter der Überschrift.
            command (callable): Wird beim Klick auf den Button aufgerufen.
        """
        super().__init__(master, fg_color=SURFACE, border_width=1,
                         border_color=BORDER, corner_radius=6)
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self, text=title, anchor="w",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
                         row=0, column=0, sticky="ew", padx=PAD, pady=(PAD, 0))

        self.hint_label = ctk.CTkLabel(self, text=hint, anchor="w", justify="left",
                                       text_color=TEXT_DIM, font=ctk.CTkFont(size=11))
        self.hint_label.grid(row=1, column=0, sticky="ew", padx=PAD, pady=(2, 8))

        self.name_label = ctk.CTkLabel(self, text="Keine Datei gewählt", anchor="w",
                                       justify="left", font=ctk.CTkFont(size=12))
        self.name_label.grid(row=2, column=0, sticky="ew", padx=PAD)

        self.meta_label = ctk.CTkLabel(self, text="", anchor="w", justify="left",
                                       text_color=TEXT_DIM, font=ctk.CTkFont(size=11))
        self.meta_label.grid(row=3, column=0, sticky="ew", padx=PAD, pady=(1, PAD))

        self.button = ctk.CTkButton(self, text="Auswählen", width=110, height=30,
                                    command=command, fg_color=ACCENT,
                                    hover_color=ACCENT_HOVER)
        self.button.grid(row=0, column=1, rowspan=4, sticky="e", padx=PAD)

    def set_file(self, name, meta, ok=True):
        """
        Zeigt die gewählte Datei an.

        Parameters:
            name (str): Dateiname.
            meta (str): Zusatzangaben wie Zeilenzahl und Größe.
            ok (bool): False färbt die Zusatzangabe als Fehler ein.
        """
        self.name_label.configure(text=name)
        self.meta_label.configure(text=meta, text_color=TEXT_DIM if ok else ERROR_COLOR)
        self.button.configure(text="Andere Datei")


class KbartCard(ctk.CTkFrame):
    """Auswahlkarte für eine oder mehrere KBART-Dateien mit Art der Liste."""

    # pylint: disable=too-many-ancestors

    def __init__(self, master, on_add, on_kind, on_remove):
        """
        Erzeugt die Karte.

        Parameters:
            master: Übergeordnetes Widget.
            on_add (callable): Wird beim Klick auf "Hinzufügen" aufgerufen.
            on_kind (callable): Erhält Pfad und neue Art einer Datei.
            on_remove (callable): Erhält den Pfad der zu entfernenden Datei.
        """
        super().__init__(master, fg_color=SURFACE, border_width=1,
                         border_color=BORDER, corner_radius=6)
        self.on_kind = on_kind
        self.on_remove = on_remove
        self.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(self, text="1 \u00b7 KBART-Dateien", anchor="w",
                     font=ctk.CTkFont(size=13, weight="bold")).grid(
                         row=0, column=0, sticky="ew", padx=PAD, pady=(PAD, 0))
        ctk.CTkLabel(self, text="Tab-getrennte Dateien des Anbieters, auch mehrere",
                     anchor="w", text_color=TEXT_DIM, font=ctk.CTkFont(size=11)).grid(
                         row=1, column=0, sticky="ew", padx=PAD, pady=(2, 4))
        ctk.CTkButton(self, text="Hinzufügen", width=110, height=30, command=on_add,
                      fg_color=ACCENT, hover_color=ACCENT_HOVER).grid(
                          row=0, column=1, rowspan=2, sticky="e", padx=PAD, pady=(PAD, 0))

        self.rows = ctk.CTkFrame(self, fg_color="transparent")
        self.rows.grid(row=2, column=0, columnspan=2, sticky="ew", padx=PAD, pady=(0, 8))
        self.rows.grid_columnconfigure(0, weight=1)
        self.show_files({})

    def show_files(self, kbarts):
        """
        Zeigt die geladenen Dateien an.

        Parameters:
            kbarts (dict): KbartList je Dateipfad.
        """
        for widget in self.rows.winfo_children():
            widget.destroy()
        if not kbarts:
            ctk.CTkLabel(self.rows, text="Keine Datei gewählt", anchor="w",
                         font=ctk.CTkFont(size=12)).grid(row=0, column=0, sticky="ew")
        for row, (path, entry) in enumerate(kbarts.items()):
            # Vorne kürzen: Die Art der Liste steht meist hinten im Namen.
            name = entry.name
            if len(name) > 42:
                name = f"{name[:3]}\u2026{name[-38:]}"
            ctk.CTkLabel(self.rows, text=name, anchor="w", font=ctk.CTkFont(size=12)).grid(
                row=row, column=0, sticky="ew", pady=2)
            menu = ctk.CTkOptionMenu(
                self.rows, values=list(LIST_KINDS), width=118, height=26,
                command=lambda kind, path=path: self.on_kind(path, kind),
                fg_color=ACCENT, button_color=ACCENT_HOVER, button_hover_color=ACCENT)
            menu.set(entry.kind)
            menu.grid(row=row, column=1, padx=(6, 4), pady=2)
            ctk.CTkButton(self.rows, text="\u2715", width=26, height=26,
                          command=lambda path=path: self.on_remove(path),
                          fg_color="transparent", text_color=TEXT_DIM,
                          hover_color=SURFACE_SOFT).grid(row=row, column=2, pady=2)


class StatTile(ctk.CTkFrame):
    """Kachel für eine Kennzahl des Abgleichs."""

    # pylint: disable=too-many-ancestors

    def __init__(self, master, label, color=None):
        """
        Erzeugt die Kachel.

        Parameters:
            master: Übergeordnetes Widget.
            label (str): Beschriftung unter der Zahl.
            color: Farbpaar für die Zahl oder None für Standardfarbe.
        """
        super().__init__(master, fg_color=SURFACE_SOFT, corner_radius=6)
        self.value_label = ctk.CTkLabel(self, text="\u2013",
                                        font=ctk.CTkFont(size=24, weight="bold"))
        if color:
            self.value_label.configure(text_color=color)
        self.value_label.pack(anchor="w", padx=PAD, pady=(10, 0))
        ctk.CTkLabel(self, text=label, text_color=TEXT_DIM,
                     font=ctk.CTkFont(size=11)).pack(anchor="w", padx=PAD, pady=(0, 10))

    def set_value(self, value):
        """
        Setzt die angezeigte Zahl.

        Parameters:
            value (str): Anzuzeigender Text.
        """
        self.value_label.configure(text=value)
