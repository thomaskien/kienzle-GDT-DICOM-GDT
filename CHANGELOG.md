# Änderungen

## [1.2.3](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/tag/v1.2.3)

- `[mpps] grace_period = 0` löst die Rückgabe beim Abschluss ohne Nachlauf aus. Der Ausgang wird sofort benachrichtigt. Der Standard wechselt von `10` auf `0`. Explizite Werte in der TOML bleiben erhalten.
- **Nachlieferung im MPPS-Modus** · Jede neue, eindeutig zugeordnete Aufnahme nach dem ersten Paket geht sofort als eigene GDT 6310 in den Ausgang. Die Worklist bleibt unverändert. Ist der Ausgang belegt, wartet die Nachlieferung auf die Abholung des vorherigen Pakets.
- Die Nachlieferung trägt die Untersuchungszeit des ersten Pakets und zählt Bilder und Loops fortlaufend weiter. Identische Wiederholungen bleiben auch nach einem Neustart ohne weitere Ausgabe.
- Bei unklarer Zuordnung bleibt die Aufnahme in `pruefen/`. Dort schon vor dem Update abgelegte Dateien werden nicht automatisch importiert.

## 1.2.2 · Vorabversion

- **Beim Dienststart** schließt der Dienst noch offene Aufträge und beendet laufende MPPS-Nachläufe. Das gilt auch beim Update und nach einem Absturz. Gespeicherte Aufnahmen werden dem regulären GDT-Ausgang einmalig zugeordnet. Leere Aufträge erzeugen keine GDT.
- Der GDT-Eingang startet die Untersuchung. Wiederholte `IN PROGRESS`-Meldungen können weitere Kennungen für denselben Auftrag hinterlegen. Die Frist läuft ab Auftrag oder letzter neuer Aufnahme weiter.
- Der MPPS-Dienst bestätigt N-CREATE und N-SET mit `0000`, auch wenn eine Meldung nicht zugeordnet oder verarbeitet werden kann. Details stehen im Journal. C-STORE behält seine eigenen Fehlerantworten.
- `[mpps] end_statuses` enthält die Abschlusswerte. Standard sind `["COMPLETED", "DISCONTINUED"]`. Die vorhandene TOML bleibt gültig.
- `sudo kienzle-gdt-dicom-gdt --monitor` zeigt die letzten 40 technischen Meldungen und danach neue Ereignisse in Praxiszeit.

## 1.2.1 · Vorabversion

- Das Zimmer M10 kann bei **End Exam** einen zusätzlichen Eintrag ohne Bildkennung melden. MPPS signalisiert jetzt Start und Abschluss. Für die GDT zählen die zugeordneten C-STORE-Aufnahmen. Der Nachlauf startet nach jeder neuen Aufnahme erneut. `reference_timeout` bleibt lesbar und hat keine Wirkung mehr.
- Worklist-Datum und Uhrzeit richten sich nach `gdt.practice_timezone`, auch bei einem noch offenen Auftrag aus 1.2.
- Bei abgelehnten MPPS-Meldungen nennt das Protokoll N-CREATE oder N-SET, den DICOM-Status und den Grund. Patientenangaben, Kennungen und Absenderadressen bleiben aus den Meldungen heraus.
- [Update von 1.2](README.md#update) mit der bestehenden TOML. Bei langsamen Übertragungen `mpps.grace_period` anpassen. Nachlieferungen zu fertigen Paketen in `pruefen/` kontrollieren.

## 1.2 · Vorabversion

- Optionaler MPPS-Dienst für den [Test am Zimmer M10](docs/zimmer-m10.md#mpps-einrichten-und-testen). `transfer_mode = "mpps"` bündelt Bilder und Loops nach Abschluss, bei neuem gültigem Auftrag oder nach 30 Minuten Inaktivität. Die bisherigen Modi und der Standard `end_exam` bleiben erhalten.
- Der Nachlauf beträgt zehn Sekunden. Fehlende Bildreferenzen verlängern die Wartezeit auf 120 Sekunden ab Abschluss. Bei Abbruch oder nach Ablauf der Frist werden vorhandene Anlagen mit Warnung im Protokoll ausgegeben. Nachlieferungen zum fertigen Paket landen in `pruefen/`.
- Die neue Paketkonfiguration erklärt alle 35 Optionen. `--print-config` ergänzt die eigenen Werte um Standardwerte und Kommentare. Beim [direkten Update von 1.1.2](README.md#update) die lokale Konfiguration behalten.
- Die MP4-Kompatibilität aus 1.1.3 ist enthalten. Ein Test der neuen MPPS-Funktion am realen Gerät steht noch aus.

## 1.1.3

- Der MP4-Export wählt das Profil H.264 Baseline direkt über PyAV, wenn die Bibliothek diese Einstellung anbietet. Damit lassen sich Cine-Loops auch mit PyAV 14.2 und FFmpeg-Konfigurationen speichern, die den bisherigen Profilnamen ablehnen. Ältere PyAV-Versionen verwenden weiterhin die bisherige Einstellung.
- Ein zusätzlicher Test liest die erzeugte MP4 zurück und prüft das H.264-Profil und die Bildanzahl.
- Die T2med-Anleitung zeigt den Sofortversand anhand einer Testakte. Das Debian-Paket enthält die MIT-Lizenz.
- Für das Update von 1.1.2 sind keine Änderungen an der Konfiguration, am M10 oder in T2med erforderlich.

## 1.1.2

- Beim Sofortversand mit `first` oder `each` steht in Feld `6304` der vollständige Anhangstitel, z. B. `Sonografie 30.12.2026 17:04 Uhr Bild 1` oder `Sonografie 30.12.2026 17:04 Uhr Loop 2`.
- Die Einstellung `immediate_text` steuert weiterhin die Häufigkeit des Befundtextes. Zeitquelle, Zuordnung, Versand und Dateinamen bleiben unverändert.

## 1.1.1

- `immediate` sendet den Text „Sonografie 30.12.2026 17:04 Uhr automatischer Bildimport“ einmal mit der ersten Aufnahme. Das Beispiel zeigt den Zeitpunkt der Auftragsannahme in der Praxiszeitzone.
- Die Anhangstitel zählen je Untersuchung durch, etwa `Bild 01`, `Bild 02` und `Loop 03`. Der leere Messwertblock entfällt.
- `immediate_text` erlaubt die Rückkehr zur vorherigen Darstellung. Der Modus `end_exam`, die Zuordnung, die Dateinamen und die bestehenden Rückgaben bleiben unverändert.

## 1.1

- Debian-Paket `1.1-1` für das direkte Update von 1.0. Eigene TOML-Werte, Aufträge und wartende Rückgaben bleiben erhalten. Nur ein laufender Dienst wird neu gestartet.
- Gemeinsame Aushandlung der vier am Zimmer M10 beobachteten DICOM-Dienste einschließlich Ultrasound Multi-frame am Storage-Port.
- PNG für Einzelbilder und MP4 mit H.264 für Cine-Loops. Die GDT 6310 kann beide Formate gemeinsam enthalten. Doppelte Übertragungen werden weiterhin erkannt.
- Optionale Einstellungen `max_cine_mib` und `cine_fps` im Abschnitt `[dicom]`. APT installiert `python3-av` für die Videokonvertierung.
- Samba-Einrichtung einschließlich Paketinstallation als `sudo kienzle-dicom-samba` integriert. Die Freigabe wird nur durch ausdrücklichen Aufruf eingerichtet.

## 1.0

- Neuer Linux-Dienst mit Debian-/Ubuntu-Paket und systemd-Unit.
- Konfigurierbare numerische GDT-Satzart 6302 oder 6311 und Ergebnis 6310 mit PNG-Anlagen.
- Eine DICOM-Worklist-Position und zwei Versandmodi mit getrennten Zeitwerten.
- Persistente Übergabewarteschlange, Schutz vor Überschreiben und Zuordnung verspäteter Bilder.
- Optionale DICOM-Ablage, separate Prüffälle und lokale BMP-Konvertierung.
- Dokumentation für Zimmer M10 und T2med. Keine grafische Oberfläche oder interaktive Installation.
