# kienzle-gdt-dicom-gdt

**GDT 2.1 ↔ DICOM für die Sonografie unter Debian und Ubuntu**  
[Version 1.2.3](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/tag/v1.2.3) · [Änderungen](CHANGELOG.md) · [Geräteprofil](GDTGeraet_Sono_Konfiguration.json) · [Windows-Platzhalter](dummy.bat)

[Downloads](#downloads) · [MPPS am M10](#mpps-am-m10) · [Praxisbeispiel](#praxisbeispiel-für-t2med) · [Installation](#installation) · [Konfiguration](#konfiguration) · [Fehlersuche](#fehlersuche) · [Update](#update) · [Paket bauen](#aus-dem-quellcode-bauen)

Der Linux-Dienst verbindet die GDT-Schnittstelle von T2med mit einem DICOM-fähigen Ultraschallgerät. Er liest den Untersuchungsauftrag aus einer GDT-Datei und stellt ihn in der DICOM Modality Worklist (MWL) bereit. Das Gerät sendet Einzelbilder und Cine-Loops zurück. T2med erhält eine Ergebnisdatei mit PNG- und MP4-Anlagen.

Der Dienst läuft unter systemd. Er benötigt weder einen FHIR-Zugang noch eine grafische Oberfläche. Die Worklist enthält höchstens einen Eintrag. Ein neuer gültiger Auftrag schließt die laufende Untersuchung ab.

| Schritt | Richtung | Übertragung |
| --- | --- | --- |
| 1. Untersuchung anfordern | T2med → Dienst | `export/sonoexpo.gdt`, Satzart `6302` oder `6311` |
| 2. Auftrag auswählen | Ultraschallgerät → Worklist | DICOM C-FIND an `KIENZLE_WL`, TCP `11112` |
| 3. Aufnahmen senden | Ultraschallgerät → Bildempfang | DICOM C-STORE an `KIENZLE_STORE`, TCP `11113` |
| 4. Optional das Ende melden | Ultraschallgerät → MPPS | DICOM N-CREATE beim Start und N-SET beim Abschluss an `KIENZLE_MPPS`, TCP `11114` |
| 5. Ergebnis abholen | Dienst → T2med | `import/sonoimpo.gdt`, Satzart `6310`, mit Anlagen im selben Ordner |

## Downloads

**[Version 1.2.3](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/tag/v1.2.3)** unterstützt die sofortige Rückgabe bei **End Exam** und die automatische Nachlieferung verspäteter Bilder und Loops.

| Download | Verwendung |
| --- | --- |
| [Debian-Paket 1.2.3-1](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2.3/kienzle-gdt-dicom-gdt_1.2.3-1_all.deb) | [Neuinstallation](#installation) oder [direktes Update](#update) von 1.1.2 bis 1.2.2 unter Debian oder Ubuntu |
| [T2med-Profil und Platzhalter](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2.3/T2med-Sono-Windows.zip) | Einrichtung unter Windows. Ein vorhandenes Profil kann unverändert bleiben. |
| [SHA256SUMS](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2.3/SHA256SUMS) | Prüfsummen für das Debian-Paket, das Windows-Archiv und die Lizenz |

<details>
<summary>Frühere Versionen und Vorabversionen</summary>

| Version | Einsatz | Debian und Ubuntu | Windows |
| --- | --- | --- | --- |
| [1.2.2](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/tag/v1.2.2) | Vorabversion mit Live-Monitor, Neustartversand und konfigurierbarem MPPS-Abschluss | [Testpaket](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2.2/kienzle-gdt-dicom-gdt_1.2.2-1_all.deb) | [T2med-Profil und Platzhalter](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2.2/T2med-Sono-Windows.zip) |
| [1.2.1](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/tag/v1.2.1) | Vorabversion mit Korrekturen für End Exam und Worklist-Datum | [Testpaket](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2.1/kienzle-gdt-dicom-gdt_1.2.1-1_all.deb) | [T2med-Profil und Platzhalter](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2.1/T2med-Sono-Windows.zip) |
| [1.2](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/tag/v1.2) | Vorabversion mit MPPS und verbessertem MP4-Export für den M10-Praxistest | [Testpaket](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2/kienzle-gdt-dicom-gdt_1.2-1_all.deb) | [T2med-Profil und Platzhalter](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.2/T2med-Sono-Windows.zip) |
| [1.1.3](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/tag/v1.1.3) | Vorabversion mit verbessertem MP4-Export, Praxistest am M10 steht aus | [Testpaket](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.1.3/kienzle-gdt-dicom-gdt_1.1.3-1_all.deb) | [T2med-Profil und Platzhalter](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.1.3/T2med-Sono-Windows.zip) |
| [1.1.2](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/tag/v1.1.2) | Am Zimmer M10 erprobte Version | [Originalpaket](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.1.2/kienzle-gdt-dicom-gdt_1.1.2-1_all.deb) | [T2med-Profil und Platzhalter](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/releases/download/v1.1.2/T2med-Sono-Windows.zip) |

[Anleitung zu 1.1.2](https://github.com/thomaskien/kienzle-GDT-DICOM-GDT/blob/v1.1.2/README.md)

</details>

## Kompatible Ultraschallgeräte

| Hersteller | Modell | Worklist | Einzelbilder | Cine-Loops |
| --- | --- | --- | --- | --- |
| Zimmer MedizinSysteme | [M10 (SonoSys Pro)](docs/zimmer-m10.md) | C-FIND | DICOM → PNG | Ultrasound Multi-frame → MP4 |

Das Zimmer M10 ist das Referenzgerät. Version 1.2.3 wurde mit dem M10 und T2med in der Praxis erprobt. Am jeweiligen Arbeitsplatz sind die Zuordnung in T2med und die vollständige Videowiedergabe zu prüfen. Hinweise zu weiteren Geräten sind [willkommen](#rückmeldungen).

## MPPS am M10

**Mit End Exam eine Untersuchung gemeinsam zurückgeben.** Das M10 kann jede Aufnahme beim Speichern senden. Der Dienst sammelt sie bis zum Abschluss. Mit `grace_period = 0` stellt der Dienst die gespeicherten Aufnahmen direkt bei **End Exam** bereit. Später eintreffende Aufnahmen gehören weiter zur ursprünglichen Untersuchung.

1. Beim [Update](#update) die eigene Konfiguration behalten. Unter `[storage]` genau die Zeile `transfer_mode = "mpps"` setzen. Die bisherigen Werte für Worklist, Storage, Netz und GDT beibehalten. Der Abschnitt `[mpps]` ist bei Verwendung der Standardwerte optional.
2. Mit `kienzle-gdt-dicom-gdt --check-config` prüfen und den Dienst neu starten. Die Ausgabe muss `mpps` und `KIENZLE_MPPS:11114` enthalten, sofern die Standardwerte gelten.
3. Am M10 zusätzlich das [MPPS-Ziel einrichten](docs/zimmer-m10.md#mpps-einrichten-und-testen) und dem Storage-Ziel zuordnen. TCP 11114 vom M10 zum Server zulassen. Das T2med-Profil bleibt gleich.
4. Über die Worklist eine neue Testuntersuchung beginnen, zwei Bilder und einen Loop speichern. Am M10 die Untersuchung abschließen. In der [Testakte alle drei Anlagen kontrollieren](docs/t2med.md#gebündelte-rückgabe-mit-mpps). Anschließend die [Nachlieferung mit einer weiteren Aufnahme prüfen](docs/t2med.md#nachlieferung-ab-123-prüfen).

### Was löst die Rückgabe aus?

| Ereignis | Aktion im MPPS-Modus |
| --- | --- |
| Gültiger GDT-Eingang | Untersuchung starten und Worklist befüllen |
| MPPS `IN PROGRESS` | Empfang bestätigen und passende Kennung merken. Auch eine weitere Kennung für denselben Auftrag ist möglich. Der Timeout bleibt unverändert. |
| C-STORE | Zugeordnete Aufnahmen speichern. Jede neue Aufnahme startet die Inaktivitätsfrist erneut. |
| C-STORE nach dem ersten Paket | Neue, eindeutig zugeordnete Aufnahme sofort als Nachlieferung einreihen. Die Worklist bleibt unverändert. |
| MPPS `COMPLETED` | Untersuchung abschließen, sofern dieser Wert in `end_statuses` steht |
| MPPS `DISCONTINUED` | Unter derselben Bedingung mit Warnung abschließen |
| Neuer gültiger GDT-Auftrag | Vorherige Untersuchung abschließen und neuen Auftrag übernehmen |
| Timeout | Nach 30 Minuten ohne neue Aufnahme ab GDT-Eingang oder letzter neuer Aufnahme abschließen |
| Dienststart | Offenen Auftrag abschließen und ausstehende Aufnahmen sofort für den Versand einreihen |

**Der Dienst bestätigt MPPS N-CREATE und N-SET mit `0000`.** Das gilt auch bei unbekannter Kennung, unpassenden Auftragsangaben oder einem lokalen Verarbeitungsfehler. Der Monitor zeigt den Unterschied. Die Geräteanzeige allein bestätigt weder den Abschluss noch den Import. Eine unbekannte Kennung schließt keinen anderen Auftrag. Die Zugangskontrolle für DICOM und die Fehlerantworten von C-STORE bleiben erhalten.

**Sofort bei End Exam** · Seit 1.2.3 gilt unter `[mpps]` standardmäßig `grace_period = 0`. Der Dienst erstellt beim Abschluss ein Paket mit allen bereits gespeicherten Aufnahmen und stößt die Ausgabe sofort an. Ein belegter Ausgang, die Übertragung zum Freigabeordner und das Abholintervall von T2med können die Anzeige in der Akte verzögern.

**Beim Update** bleibt ein ausdrücklich gesetzter Nachlauf wie `grace_period = 10` erhalten. Wer sofort übergeben möchte, ändert die vorhandene Zeile in `[mpps]` auf `grace_period = 0`. Ein positiver Wert wartet ab dem Abschluss und erneut ab jeder neuen Aufnahme die eingestellte Sekundenzahl. In dieser Zeit begonnene Konvertierungen dürfen fertig werden.

Nur ein gültiger GDT-Auftrag beginnt eine Untersuchung. MPPS liefert zusätzliche Meldungen. Der Dienst ignoriert die MPPS-Bildliste vollständig, auch bei leeren oder unvollständigen Einträgen. Für das Paket zählen die per C-STORE empfangenen und eindeutig zugeordneten Aufnahmen. **Fehlende Übertragungen erkennt der Dienst dadurch nicht.** Die Gerätewarteschlange prüfen. Ein längerer Nachlauf kann bei langsamen Verbindungen oder langen Loops mehrere Rückgaben vermeiden.

**Nachlieferung ab 1.2.3** · Sobald das erste Paket erstellt ist, reiht der Dienst jede weitere eindeutig zugeordnete Aufnahme ohne erneuten Nachlauf als eigene GDT 6310 ein. Das gilt bei `grace_period = 0` auch für Loops, die beim Abschluss noch konvertiert werden. Nur die neue Aufnahme ist enthalten. Falls T2med die vorige Datei noch nicht abgeholt hat, wartet das neue Paket im Ausgang. Die Untersuchung bleibt abgeschlossen, auch wenn bereits ein anderer Patient in der Worklist steht.

Sind zum Beispiel drei Bilder im ersten Paket, erhält ein verspäteter Loop den Titel `Sonografie 14.05.2026 09:15 Uhr Loop 4`. Der Text in `6220` lautet `Sonografie 14.05.2026 09:15 Uhr - Nachlieferung`. Die Zeit stammt aus dem ersten Paket. Wiederholt das Gerät dieselbe Aufnahme unverändert, entsteht keine weitere GDT.

War beim Abschluss noch keine Aufnahme da, entsteht keine leere GDT. Für die ersten Bilder gilt der eingestellte Nachlauf. Je GDT sind maximal 500 Anlagen möglich. Größere Studien werden aufgeteilt.

## Praxisbeispiel für T2med

Für die sofortige Rückgabe mit einem Befundtext pro Aufnahme sind zwei Einstellungen wichtig. **`transfer_mode` bestimmt den Versandzeitpunkt. `immediate_text` bestimmt, wie oft der Dienst den Befundtext mitsendet.**

In `/etc/kienzle-gdt-dicom-gdt/config.toml` die folgenden Werte in den **bereits vorhandenen** Abschnitten setzen. Fehlende Schlüssel ergänzen. Jeden Abschnitt und jeden Schlüssel darin nur einmal anlegen.

```toml
[gdt]
satzart = 6302
immediate_text = "each"
practice_timezone = "Europe/Berlin"

[storage]
transfer_mode = "immediate"
```

Bei diesem Profil liefert jede Aufnahme eine eigene GDT. Für die zweite Aufnahme einer Untersuchung kann T2med folgende Texte aus der Datei übernehmen.

| GDT-Feld | Inhalt |
| --- | --- |
| `6220` · Befundtext | Sonografie 14.05.2026 09:15 Uhr automatischer Bildimport |
| `6304` · Anhangstitel | Sonografie 14.05.2026 09:15 Uhr Bild 2 |

Ein anschließender Clip heißt `Sonografie 14.05.2026 09:15 Uhr Loop 3`. Die Nummer folgt der Empfangsreihenfolge und beginnt bei einem neuen Auftrag wieder bei 1. Ein Duplikat verbraucht keine Nummer.

Der [Screenshot aus einer T2med-Testakte](docs/t2med.md#beispiel-aus-einer-t2med-testakte) zeigt, wie die fortlaufenden Bildtitel und der wiederholte Befundtext in der Karteikarte erscheinen.

**Datum und Uhrzeit im Text** stammen vom Eingang des Auftrags in die Worklist, umgerechnet in die Praxiszeitzone. Die GDT-Felder `6200` und `6201` übernehmen `StudyDate` und `StudyTime` aus DICOM. Fehlen verwertbare Angaben, verwendet der Dienst die Empfangszeit des Servers. Bei abweichenden Zeiten die Uhr und Zeitzone des Ultraschallgeräts prüfen.

Die Paketvorgaben sind `transfer_mode = "end_exam"` und `immediate_text = "first"`. [Alle Versand- und Textoptionen](#versand-und-befundtext) sind weiter unten erklärt.

## Installation

Benötigt werden Linux mit systemd, Python ab 3.10, lokaler Speicher für die Datenbank und gemeinsam zugängliche Austauschordner. Das Paket ist architekturunabhängig. APT installiert die benötigten Systempakete einschließlich `python3-av` und `tzdata`.

### 1. Debian-Paket installieren

Im Ordner mit der Paketdatei ausführen. Liegt die zugehörige `SHA256SUMS` vor, lässt sich die Datei vorher mit `sha256sum --ignore-missing -c SHA256SUMS` prüfen.

```sh
sudo apt install ./kienzle-gdt-dicom-gdt_1.2.3-1_all.deb
kienzle-gdt-dicom-gdt --version
```

Bei der Erstinstallation wird das Systemkonto `kienzle-gdt-dicom-gdt` angelegt. Der Dienst bleibt zunächst ausgeschaltet. Die DICOM-Vorgaben erlauben nur lokale Verbindungen über `127.0.0.1`. Die Paketinstallation richtet keine Freigabe ein und ändert keine Firewall-Regeln.

Bei einer vorhandenen Installation direkt zum [Update](#update) wechseln.

### 2. Austauschordner wählen

Die Ordnernamen gelten aus Sicht von T2med. In `export` schreibt T2med den Auftrag. Aus `import` holt T2med das Ergebnis.

#### Vorhandener Dateiserver

Die Freigabe mit den Unterordnern `export` und `import` systemweit einbinden, beispielsweise unter `/mnt/gdt`. Das Dienstkonto benötigt Rechte zum Lesen, Schreiben, Umbenennen und Löschen. Die [Anleitung für einen externen SMB-Server](docs/t2med.md) beschreibt die Einrichtung mit `cifs-utils`. Die [TOML-Vorlage für einen Mount](config/config.example.toml) enthält die Standardpfade.

#### Samba auf dem Linux-Rechner

Das Paket enthält den optionalen Befehl `kienzle-dicom-samba`. Er installiert fehlende Samba-Pakete, sichert die Konfiguration, erstellt die Freigabe `kienzleDICOM` und setzt die drei Verzeichniseinstellungen in `[gdt]`. Der Dienst greift direkt auf lokale Ordner zu. Siehe [Samba-Anleitung](docs/samba.md) und [TOML-Vorlage für lokales Samba](config/config.samba.example.toml).

> **Achtung bei Gastzugriff**  
> Der folgende Befehl richtet eine beschreibbare Gastfreigabe ein. Gäste aus allen Netzen, die der SMB-Server zulässt, können die Dateien ohne Kennwort lesen, ändern und löschen. `allowed_network` begrenzt nur DICOM. Für Patientendaten eine zugriffsbeschränkte Freigabe mit eigenen Konten vorsehen. Die Gastvariante nur in einem abgeschotteten Testnetz ausführen.

```sh
sudo kienzle-dicom-samba
```

### 3. T2med einrichten

1. Die Dateien [GDTGeraet_Sono_Konfiguration.json](GDTGeraet_Sono_Konfiguration.json) und [dummy.bat](dummy.bat) aus diesem Repository auf dem Windows-Arbeitsplatz bereitstellen. Das `.deb` installiert nur die Linux-Seite.
2. `dummy.bat` auf jedem beteiligten Windows-Arbeitsplatz nach **`C:\dummy.bat`** kopieren. Der Platzhalter enthält nur `exit` und beendet sich sofort. Er startet keinen Viewer. Bei einem anderen Speicherort den Programmpfad in T2med entsprechend ändern. Eine bereits vorhandene Datei vor dem Ersetzen prüfen.
3. Im T2med-Hauptmenü **Geräte verwalten** öffnen und das JSON über **Importieren** als Geräteprofil laden. Das Profil heißt `Sono`. Bei einem bereits vorhandenen Gerät zuerst dessen Einstellungen sichern und die Stationszuordnung prüfen.
4. Überprüfen, ob die Ordner, GDT-Kennungen und die Satzart zur Linux-Konfiguration passen. **Anhänge übernehmen** und **Inhaltsbeschreibung übernehmen** sind in der Vorlage aktiviert. Die Einstellungen für Annahme ohne Messauftrag und automatische Zuordnung vor dem ersten Test prüfen. Siehe [T2med-Einrichtung](docs/t2med.md) und [T2med-Hilfe](https://hilfe.t2med.de/schnittstellen/geraeteanbindung-ueber-gdt/).

| Richtung | Pfad im T2med-Profil | Beispiel mit Freigabe | Lokaler Pfad bei integriertem Samba |
| --- | --- | --- | --- |
| Auftrag | `S:\export` | `\\SERVER\kienzleDICOM\export` | `/srv/samba/kienzleDICOM/export` |
| Ergebnis | `S:\import` | `\\SERVER\kienzleDICOM\import` | `/srv/samba/kienzleDICOM/import` |

`SERVER` durch den Servernamen ersetzen. Bei Verwendung der Laufwerkszuordnung muss `S:` am jeweiligen Arbeitsplatz auf `\\SERVER\kienzleDICOM` zeigen. Für einen anderen Dateiserver die Pfade entsprechend anpassen. Nur ein Dienst darf dieselben Austauschdateien verwalten.

### 4. DICOM am Server und Gerät einrichten

```sh
sudoedit /etc/kienzle-gdt-dicom-gdt/config.toml
```

Das folgende Beispiel ergänzt die Einstellungen aus dem [Praxisbeispiel](#praxisbeispiel-für-t2med). Es erlaubt einem Gerät mit der Adresse `192.168.50.20` den Zugriff auf den Server `192.168.50.10`. Beide Adressen und den lokalen AE-Titel des Geräts an das eigene Netz anpassen. Ein AE-Titel (Application Entity Title) bezeichnet einen DICOM-Kommunikationspartner.

```toml
[dicom]
bind_ip = "192.168.50.10"
allowed_network = "192.168.50.20/32"
device_ae = "M10"
```

Am [Zimmer M10](docs/zimmer-m10.md) für alle eingerichteten Ziele die **IP des Linux-Servers** verwenden. Bei den Standardwerten ist die Worklist unter `KIENZLE_WL` auf Port `11112` und der Bildempfang unter `KIENZLE_STORE` auf Port `11113` erreichbar. Groß- und Kleinschreibung beachten. Bei vorhandenen Installationen gelten die konfigurierten AE-Titel. Ein bereits auf beiden Seiten eingerichtetes `KIENZLE_ST` bleibt gültig.

Das M10 steuert, wann es Bilder und Clips an den Server sendet. Für den Sofortversand am Gerät den Versand beim Speichern für Bilder und Cine-Aufnahmen aktivieren. Der Linux-Dienst kann eine Aufnahme erst nach dem Empfang weitergeben. Die [Zimmer-Anleitung zum Speichern](https://zimmer.de/wp-content/uploads/2020/10/DE_10105019_GA_SonoSys_Pro_V1_0720.pdf#page=39) beschreibt die beiden Optionen.

### 5. Prüfen und starten

```sh
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --check-config
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --check
sudo systemctl enable --now kienzle-gdt-dicom-gdt
systemctl is-active kienzle-gdt-dicom-gdt
```

Die ersten beiden Prüfungen sollten `OK` ergeben, die letzte `active`. Bei späteren Änderungen zuerst die Konfiguration prüfen und dann `sudo systemctl restart kienzle-gdt-dicom-gdt` ausführen. Bestehende GDT-Dateien und Einträge in T2med bleiben unverändert.

### 6. Testlauf

- [ ] Für alle eingerichteten Ziele am Gerät **Prüfen** ausführen. C-ECHO bestätigt die DICOM-Verbindung. Die Prüfung allein bestätigt keinen Bildtransfer.
- [ ] Einen Auftrag mit fiktiven Stammdaten in einem eigenen T2med-Testprofil auslösen. In der Worklist muss genau ein passender Eintrag erscheinen. Diesen übernehmen.
- [ ] Mit einem Testphantom zwei Bilder und einen kurzen Loop senden. Bei `immediate` drei Rückgaben, bei `end_exam` und `mpps` nach Abschluss eine gemeinsame Rückgabe erwarten.
- [ ] In der richtigen Testakte die Zuordnung, Anhangstitel und beide PNGs prüfen. Den Clip vollständig abspielen. Ein Vorschaubild allein bestätigt keine funktionierende Videowiedergabe.
- [ ] Einen zweiten Testauftrag auslösen. Der erste muss aus der Worklist verschwinden. Eine Nachlieferung zum ersten Auftrag muss der ursprünglichen Untersuchung zugeordnet bleiben.

## Konfiguration

Die Konfiguration liegt in `/etc/kienzle-gdt-dicom-gdt/config.toml`. Vollständige Beispiele gibt es für [externen SMB-Mount](config/config.example.toml) und [lokales Samba](config/config.samba.example.toml). Nach der Installation stehen beide unter `/usr/share/doc/kienzle-gdt-dicom-gdt/examples/`.

Die sieben Abschnitte enthalten zusammen 36 Optionen. `--print-config` zeigt alle wirksamen Werte mit Kommentaren. Die Tabellen nennen die Standardwerte für fehlende Schlüssel. Zeichenketten brauchen Anführungszeichen. Zahlen und die Wahrheitswerte `true` und `false` stehen ohne Anführungszeichen. Unbekannte Optionen, falsche Datentypen und doppelte Schlüssel verhindern den Start.

### Versand und Befundtext

| `[storage] transfer_mode` | Wann entsteht die Ergebnis-GDT? | Wann verschwindet der Auftrag aus der Worklist? |
| --- | --- | --- |
| `"immediate"` | Je neuem Bild oder Loop sofort. Ist der Ausgang belegt, wartet die nächste Rückgabe. | Nach `immediate_timeout` ab der letzten neuen Aufnahme oder bei einem neuen Auftrag |
| `"end_exam"` | Alle offenen Aufnahmen einer Untersuchung gemeinsam beim Abschluss | Nach `end_exam_timeout` ab der letzten neuen Aufnahme oder bei einem neuen Auftrag |
| `"mpps"` | Gemeinsam nach dem [MPPS-Nachlauf](#mpps-am-m10), spätere Aufnahmen einzeln | Bei MPPS-Abschluss, neuem gültigem Auftrag oder Inaktivität |

Ein neuer gültiger Auftrag löst den Vorgänger in allen Modi ab, auch wenn dieselbe Person erneut aufgerufen wird. Ohne Bild gilt in `immediate` und `end_exam` der Wert `pending_timeout`, in `mpps` der Wert `[mpps] timeout`. Es entsteht keine leere Ergebnisdatei. Worklist-Abfragen, Duplikate und unzugeordnete Bilder verlängern die Fristen nicht.

**Beim Start des Dienstes** werden in allen drei Modi noch offene Aufträge abgeschlossen. Das gilt auch bei einem Update mit Neustart oder einem automatischen Neustart nach einem Ausfall. Der Dienst leert die Worklist und übergibt vorhandene, noch nicht zu Paketen gehörende Aufnahmen ohne weiteren Nachlauf. Ohne Aufnahmen entsteht keine leere GDT. Bereits versandte Bilder werden nicht erneut eingereiht. Ist die Freigabe belegt oder unerreichbar, warten die Pakete im regulären Ausgang. Vor einem geplanten Neustart Übertragungen am Gerät beenden.

Im laufenden Betrieb verwendet `end_exam` die Sendepause und den Auftragswechsel. Sehr lange Übertragungspausen können zu weiteren Rückgaben führen.

| `[gdt] immediate_text` | Befundtext in `6220` | Anhangstitel in `6304` |
| --- | --- | --- |
| `"each"` | Bei jeder Rückgabe derselbe Text mit Untersuchungsbeginn | `Sonografie 14.05.2026 09:15 Uhr Bild 2` |
| `"first"` | Nur bei der ersten Aufnahme einer Untersuchung | Wie bei `"each"`, auch bei Folgeaufnahmen |
| `"classic"` | Ausführliche Ausgabe wie in 1.1 mit Messwertblock | `Sonographie 14.05.2026 - Bild 1 von 1` |

`immediate_text` wirkt nur beim Sofortversand. Wenn T2med bei `"first"` einen eigenen Ersatztext für weitere Aufnahmen anzeigt, liefert `"each"` für jede Rückgabe den gewünschten Text. Die Darstellung in der Karteikarte hängt zusätzlich vom Geräteprofil in T2med ab.

### `[gdt]` – Dateien, Kennungen und Beschriftung

| Schlüssel | Standard | Bedeutung |
| --- | --- | --- |
| `mountpoint` | `"/mnt/gdt"` | Zu prüfender Einhängepunkt. `""` für lokale Ordner, auch bei Samba auf demselben Server |
| `input_directory` | `"/mnt/gdt/export"` | T2med schreibt Aufträge hierhin |
| `output_directory` | `"/mnt/gdt/import"` | T2med holt hier Ergebnis und Anlagen ab |
| `input_filename` | `"sonoexpo.gdt"` | Name der eingehenden Auftragsdatei |
| `output_filename` | `"sonoimpo.gdt"` | Name der ausgehenden Ergebnisdatei |
| `satzart` | `6302` | Feld `8000` des Auftrags. `6302` für Neuaufruf oder `6311` für Wiederaufruf |
| `immediate_text` | `"first"` | Häufigkeit und Format des Textes bei `immediate`. Möglich sind `"first"`, `"each"` und `"classic"` |
| `practice_timezone` | `"Europe/Berlin"` | Zeitzonenname aus `tzdata` für Worklist-Datum, Worklist-Uhrzeit und Untersuchungsbeginn im Text, einschließlich Sommerzeit |
| `device_id` | `"DS_ID"` | GDT-Gerätekennung, im Auftrag Feld `8315`, höchstens 8 Zeichen |
| `practice_id` | `"T2MED_PX"` | GDT-Kennung der Praxissoftware, im Auftrag Feld `8316`, höchstens 8 Zeichen |
| `procedure` | `"SONO00"` | Untersuchungsverfahren in Feld `8402`, höchstens 6 Zeichen |
| `poll_interval` | `1` | Prüfintervall in Sekunden, 1 bis 60. Der Dienst übernimmt die Datei nach zwei übereinstimmenden Prüfungen. |

Pro Installation gilt eine Eingangssatzart. Auch bei `6311` entsteht eine neue Untersuchung mit eigener Studien-UID. Ein früherer Befund wird dabei weder geöffnet noch überschrieben. Reine Stammdaten (`6301`), abweichende Satzarten und fehlerhafte Aufträge kommen in den lokalen Ordner `pruefen/`. Sie ersetzen keinen aktiven Auftrag.

Das Profil erwartet eine numerische Patienten-ID mit 1 bis 10 Ziffern und einem Wert größer null. Führende Nullen bleiben erhalten. Name, Vorname, Geburtsdatum, GDT-Kennungen und Verfahren müssen vorliegen. Die Ausgabe verwendet immer `6310` mit vertauschten Absender- und Empfängerkennungen. Details stehen in der [Feldübersicht für T2med](docs/t2med.md) und in der [GDT-2.1-Spezifikation](https://www.qms-standards.de/files/GDT_2_1_0501_english.pdf#page=21).

Für die drei Kennungen sind ASCII-Buchstaben, Ziffern, Bindestrich und Unterstrich zulässig. Die beiden Dateinamen müssen sich unterscheiden und dürfen keine Verzeichnisse enthalten. Verzeichnisse als absolute Linux-Pfade eintragen. Bei gesetztem `mountpoint` müssen beide Austauschordner darunter liegen. Fehlt der Mount, legt der Dienst keine lokalen Ersatzordner an.

### `[dicom]` – Netzwerk und Aufnahmen

| Schlüssel | Standard | Bedeutung |
| --- | --- | --- |
| `bind_ip` | `"127.0.0.1"` | Lokale IPv4-Adresse des Linux-Servers für alle DICOM-Dienste |
| `allowed_network` | `"127.0.0.1/32"` | Genau ein zugelassenes IPv4-Netz. `/32` erlaubt ein einzelnes Gerät, `192.168.50.0/24` ein Teilnetz. Eine kommagetrennte Liste ist ungültig. |
| `device_ae` | `""` | Aufrufender AE-Titel des Ultraschallgeräts. Leer erlaubt jeden aufrufenden AE im freigegebenen Netz |
| `max_file_mib` | `32` | Größenlimit je Einzelbild, 1 bis 128 MiB |
| `max_cine_mib` | `256` | Größenlimit je Loop, 1 bis 512 MiB |
| `cine_fps` | `25` | Ersatzbildrate bei fehlender Zeitangabe, 1 bis 240 Bilder pro Sekunde |

### `[worklist]` – Auftragsabfrage

| Schlüssel | Standard | Bedeutung |
| --- | --- | --- |
| `ae_title` | `"KIENZLE_WL"` | Ziel-AE der Worklist für C-FIND und C-ECHO |
| `port` | `11112` | TCP-Port der Worklist |

### `[storage]` – Bildempfang und Fristen

| Schlüssel | Standard | Bedeutung |
| --- | --- | --- |
| `ae_title` | `"KIENZLE_STORE"` | Ziel-AE des Bildempfangs für C-STORE und C-ECHO |
| `port` | `11113` | TCP-Port des Bildempfangs |
| `transfer_mode` | `"end_exam"` | `"immediate"` für Sofortversand, `"end_exam"` für gemeinsame Rückgabe nach Pause oder `"mpps"` für Abschluss mit Nachlauf |
| `end_exam_timeout` | `120` | Wartezeit nach der letzten neuen Aufnahme in `end_exam` |
| `immediate_timeout` | `900` | Ablaufzeit des Worklist-Eintrags nach der letzten neuen Aufnahme bei Sofortversand |
| `pending_timeout` | `1800` | Ablauf ohne Aufnahme in `end_exam` und `immediate` ab Auftragsannahme |

### `[mpps]` – Untersuchungsabschluss

Nur bei `transfer_mode = "mpps"` öffnet der Dienst den dritten Port. Für die Zuordnung erwartet er bei N-CREATE die Patienten-ID und genau einen geplanten Schritt mit passender Studien-UID. Weitere Kennungen desselben Geräts dürfen zum selben offenen Auftrag gehören. Ein N-SET benötigt eine zugeordnete MPPS-Kennung sowie die passende Absender-IP und den aufrufenden AE-Titel. Ein verspäteter Abschluss ändert keinen nachfolgenden Auftrag.

Das M10 sendet bei **End Exam** im DICOM-Feld `PerformedProcedureStepStatus` (0040,0252) den Text `COMPLETED`. Zum Ergänzen eines weiteren Abschlusswertes die Zeile im vorhandenen Abschnitt ändern.

```toml
[mpps]
end_statuses = ["COMPLETED", "DISCONTINUED", "FINISHED"]
```

Der Dienst vergleicht den vollständigen Status nach Entfernen äußerer Leerzeichen. Pro Wert sind 1 bis 16 Großbuchstaben, Ziffern, Leerzeichen oder Unterstriche zulässig. `IN PROGRESS` ist reserviert. Bei `[]` bleiben Auftragswechsel, Timeout und Dienststart als Abschlusswege aktiv.

| Schlüssel | Standard | Bedeutung |
| --- | --- | --- |
| `ae_title` | `"KIENZLE_MPPS"` | Ziel-AE für N-CREATE, N-SET und C-ECHO |
| `port` | `11114` | TCP-Port am Linux-Server |
| `end_statuses` | `["COMPLETED", "DISCONTINUED"]` | Jeder aufgeführte N-SET-Status kann den zugeordneten Auftrag abschließen. |
| `timeout` | `1800` | Sekunden ohne neue Aufnahme bis zum Abschluss |
| `grace_period` | `0` | `0` übergibt sofort. Ein positiver Wert bündelt Aufnahmen nach Abschluss und erneuert den Nachlauf bei jeder neuen Aufnahme. |
| `reference_timeout` | `120` | Nur zur Kompatibilität mit 1.2 lesbar. Seit 1.2.1 ohne Wirkung. Für den Nachlauf gilt `grace_period`. |

Alle Zeitangaben hier sind ganze Sekunden. Nur `grace_period` darf null sein. Die aktiven Ports müssen sich unterscheiden und zwischen 1024 und 65535 liegen. AE-Titel dürfen bis zu 16 Zeichen enthalten. Zulässig sind ASCII-Buchstaben, Ziffern, Punkt, Bindestrich, Unterstrich und innenliegende Leerzeichen.

### `[archive]` – Zusätzliches DICOM-Archiv

| Schlüssel | Standard | Bedeutung |
| --- | --- | --- |
| `enabled` | `false` | `true` speichert zusätzlich je zugeordnetem DICOM-Objekt eine Part-10-Datei |
| `directory` | `"/var/lib/kienzle-gdt-dicom-gdt/archive"` | Geschützter Archivordner außerhalb der Austauschordner |

### `[service]` – Lokaler Zustand und Protokoll

| Schlüssel | Standard | Bedeutung |
| --- | --- | --- |
| `state_directory` | `"/var/lib/kienzle-gdt-dicom-gdt"` | Lokaler Ordner für `state.sqlite3`, `service.lock` und `pruefen/`. Außerhalb der Freigabe belassen |
| `log_level` | `"INFO"` | Protokollstufe für journald. Gültig sind `"INFO"`, `"WARNING"` und `"ERROR"` |

## Bildformate und Zuordnung

| Eingang per DICOM | Ausgabe | Grenzen |
| --- | --- | --- |
| Ultrasound Image, Secondary Capture oder Ultrasound Multi-frame mit einem Bild | PNG | Bis 8192 Pixel pro Kante und 16.777.216 Pixel insgesamt |
| Ultrasound Multi-frame mit mehreren Bildern | MP4 mit H.264, ohne Ton | Bis 4096 Bilder, 4096 Pixel pro Kante und 1.073.741.824 Pixel über alle Bilder |

Unterstützt werden 8-Bit-Bilddaten in `MONOCHROME2`, `RGB`, `YBR_FULL` und `YBR_FULL_422`. Die Übertragung kann unkomprimiert, mit RLE oder JPEG Baseline erfolgen. Eingebettete MPEG-Videos, proprietäre Rohdaten, 16-Bit-Bilder, DICOM SR und Storage Commitment werden nicht unterstützt.

Für die Bildfolge verwendet der Dienst in dieser Reihenfolge `FrameTimeVector`, `FrameTime`, `CineRate`, `RecommendedDisplayFrameRate` und ersatzweise `cine_fps`. Ungerade Bildmaße werden um eine Randzeile oder -spalte ergänzt. Die MP4 wird zur Kontrolle vollständig dekodiert. PNG bewahrt die dekodierten Pixel. **MP4 ist eine verlustbehaftete Wiedergabekopie.** Wer die empfangenen DICOM-Objekte dauerhaft benötigt, sollte das zusätzliche Archiv aktivieren oder sie anderweitig sichern.

Die Größenprüfung erfolgt nach dem Empfang im Arbeitsspeicher. Große Loops und gleichzeitige Übertragungen können mehr Speicher benötigen, als das Größenlimit eines einzelnen Objekts vermuten lässt.

### Was bei der Übergabe passiert

1. Der Dienst übernimmt die stabile Auftragsdatei unter einem temporären Namen. Nach dauerhafter Verarbeitung entfernt er die Arbeitsdatei. Nach einem Neustart kann er unterbrochene Übernahmen fortsetzen.
2. `StudyInstanceUID` und Patienten-ID müssen zum Auftrag passen. Übermittelte Auftragsreferenzen und Stammdaten dürfen nicht widersprechen. Identische Wiederholungen einer SOP Instance UID erzeugen keine weitere Rückgabe. Dieselbe UID mit anderem Inhalt wird abgewiesen.
3. Bei unklarer Zuordnung landet das DICOM-Objekt unter `pruefen/`. Ein erfolgreicher C-STORE kann auch diese gesicherte Ablage bestätigen. Solche Objekte bleiben ohne automatische GDT-Rückgabe. Eindeutige Nachlieferungen gehören zur ursprünglichen Untersuchung, auch nach einem Patientenwechsel.
4. Der Dienst stellt alle Anlagen vor `sonoimpo.gdt` bereit. Feld `6305` verweist mit einem relativen Dateinamen auf die jeweilige Anlage. Der Dienst überschreibt keine fremden Dateien und hält nur eine GDT gleichzeitig zur Abholung bereit.
5. T2med muss die GDT nach der Übernahme entfernen oder umbenennen. Fehlt sie bei zwei Prüfungen mit erreichbarem Ziel, markiert der Dienst das Paket als `collected` und entfernt die zwischengespeicherten Bilddaten aus der Datenbank.

**`collected` bestätigt die beobachtete Abholung.** Ob alle Anlagen in der richtigen Akte angekommen sind, lässt sich nur in der Praxissoftware feststellen. PNG- und MP4-Dateien im Übergabeordner bleiben für T2med verfügbar. Vor einer Löschung prüfen, ob T2med diese Dateien kopiert oder noch darauf verweist.

## Betrieb und Diagnose

**Live-Monitor** · Mit Leserechten für das systemd-Journal ausführen.

```sh
sudo kienzle-gdt-dicom-gdt --monitor
```

Der Monitor zeigt die letzten 40 passenden Meldungen und danach laufend neue Ereignisse in Praxiszeit. Für die vollständige Ausgabe `log_level = "INFO"` in `[service]` verwenden. `Strg+C` beendet nur die Anzeige. Der Monitor öffnet keine DICOM-Ports und startet keinen Versand. Er zeigt technische Dienstmeldungen statt DICOM-Rohdaten.

| Meldung | Bedeutung |
| --- | --- |
| `FIND` und `STORE` | Worklist-Treffer und Bildempfang |
| `MPPS · IN PROGRESS` | Die Kennung kann dem offenen GDT-Auftrag zugeordnet werden, wenn „Kennung zugeordnet“ folgt. |
| `bestätigt 0000 · ignoriert` | Die Antwort ans Gerät ist positiv. Der Grund für die verworfene Meldung folgt in derselben Zeile. |
| `Verarbeitung fehlgeschlagen` | Der Dienst konnte die Meldung intern nicht verarbeiten. Speicher und Dienstprotokoll prüfen. |
| `Abschluss` | Bei erfolgreicher Zuordnung erfolgt die Übergabe sofort oder nach dem eingestellten Nachlauf. |
| `Nachlieferung als eigenes GDT-Paket eingereiht` | Eine neue Aufnahme zur abgeschlossenen Untersuchung wartet auf die Übergabe. |
| `publishing`, `waiting`, `collected` | Bereitstellung, Warten auf Abholung und beobachtete Abholung durch das PVS |

Weitere Prüfungen

```sh
systemctl status kienzle-gdt-dicom-gdt
sudo journalctl -u kienzle-gdt-dicom-gdt -n 50 --no-pager
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --status
```

`--status` zeigt die Anzahl aktiver Aufträge (`active`), MPPS-Studien im Nachlauf (`mpps_waiting`), zwischengespeicherter Aufnahmen (`buffered`), offene Pakete (`packets`) und die Anzahl der Dateien im Prüfordner (`review`). Der Prüfordner kann auch ältere Fälle enthalten.

### Kommandozeile

| Option von `kienzle-gdt-dicom-gdt` | Funktion |
| --- | --- |
| `--help` oder `-h` | Hilfe anzeigen |
| `--version` | Programmversion anzeigen |
| `--config DATEI` | Andere TOML-Datei für diesen Aufruf wählen |
| `--print-config` | Alle wirksamen Einstellungen als kommentierte TOML ausgeben, auch bei älteren Konfigurationsdateien |
| `--check-config` | TOML und Werte prüfen, ohne die DICOM-Dienste zu starten |
| `--check` | Zusätzlich H.264-Codecs, Mount und lokale Ordnerrechte prüfen |
| `--monitor` | Letzte 40 technische Meldungen und Live-Anzeige aus dem systemd-Journal |
| `--status` | Lokale Warteschlange und Prüffälle als JSON anzeigen |
| `--resolve ID retry` | Eine unterbrochene Übergabe nach Prüfung erneut bereitstellen |
| `--resolve ID collected` | Eine bestätigte Übernahme abschließen und den Bildpuffer freigeben |
| `--bmp-to-png QUELLE ZIEL` | Einzelne lokale BMP-Datei in PNG umwandeln, ohne ein vorhandenes Ziel zu überschreiben |

Ohne Aktionsoption läuft der Dienst im Vordergrund. Pro Zustandsverzeichnis darf nur eine Instanz aktiv sein. Die BMP-Konvertierung ist unabhängig von der DICOM-Annahme und ordnet lose Dateien keiner Untersuchung zu.

```sh
kienzle-gdt-dicom-gdt --bmp-to-png /pfad/bild.bmp /pfad/bild.png
```

### Fehlersuche

| Beobachtung | Nächster Schritt |
| --- | --- |
| `storage.transfer_mode muss end_exam, immediate oder mpps sein` | Unter `[storage]` genau einen [Versandmodus](#versand-und-befundtext) wählen. `immediate_text = "each"` gehört in `[gdt]`. Mit `--check-config` prüfen. |
| `GDT-Mount fehlt` | Einhängepunkt kontrollieren. Bei lokalem Samba `mountpoint = ""` und die lokalen Ordner unter `/srv/samba/kienzleDICOM/` prüfen. |
| Worklist leer | Auftragsdatum in der Praxiszeitzone mit der Suche am Gerät vergleichen. Um Mitternacht ggf. gestern und heute abfragen. Exportpfad, Satzart, GDT-IDs, Verfahren, Gerätefilter und `pruefen/` prüfen. |
| MPPS bestätigt, kein Abschluss | Im Monitor die Zuordnung und `end_statuses` prüfen. Bei intern `0112` fehlt die Kennung, bei `0124` weichen Absender-IP oder AE-Titel ab. [Hinweise zum M10](docs/zimmer-m10.md#mpps-einrichten-und-testen) |
| Einzelne Aufnahmen nach End Exam fehlen | Gerätewarteschlange und STORE-Meldungen prüfen. Bei einer Nachlieferung muss T2med zunächst die vorige GDT abholen. Bei unklarer Zuordnung `pruefen/` kontrollieren. |
| Ping erfolgreich, DICOM-Prüfung schlägt fehl | IP, TCP-Port, aufrufenden AE, Ziel-AE, `allowed_network` und Firewall vergleichen. Beide Ziele getrennt prüfen. |
| Bild oder Loop fehlt | Gerätewarteschlange, DICOM-Format, Zuordnung und `review` prüfen. Vor einem erneuten Versand die Zielakte kontrollieren. |
| Ersatztext oder unvollständiger Bildtitel in T2med | `immediate_text = "each"` in `[gdt]` und die Übernahme der Inhaltsbeschreibung im Geräteprofil prüfen. Einen neuen Testauftrag verwenden. |
| `ready` | Ausgang belegt oder nicht erreichbar. Rechte, vorhandene Dateien und das Umbenennen ohne Überschreiben prüfen. |
| `waiting` | Ergebnis liegt zur Abholung bereit. Den T2med-Importpfad und die Verarbeitung der GDT prüfen. |
| `publishing` bleibt bestehen | Übergabe könnte zwischen Bereitstellung und Bestätigung unterbrochen worden sein. Zielakte und Importprotokoll prüfen. |

`--check` schreibt keine Testdateien. Beim Testlauf muss das Dateisystem das atomare Umbenennen ohne Überschreiben unterstützen (`renameat2` mit `RENAME_NOREPLACE`). Den Dienst erst nach Klärung offener Pakete auf andere GDT-Pfade oder Kennungen umstellen.

<details>
<summary>Eine unterbrochene Übergabe manuell klären</summary>

Nur für das vorderste Paket im Zustand `publishing`, wenn die ursprüngliche Ergebnis-GDT fehlt und der Zielordner erreichbar ist. Die Paketnummer mit `--status` ermitteln und den Dienst mit `sudo systemctl stop kienzle-gdt-dicom-gdt` anhalten. Im Beispiel ist die Paketnummer `42`. Je nach Prüfergebnis **genau einen** Befehl wählen.

Falls die Übernahme sicher ausgeblieben ist, erneut bereitstellen.

```sh
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --resolve 42 retry
```

Falls die Übernahme in die richtige Akte bestätigt wurde, den Zwischenspeicher freigeben.

```sh
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --resolve 42 collected
```

Bei unklarem Ergebnis keine der beiden Aktionen ausführen. Nach der Klärung den Dienst mit `sudo systemctl start kienzle-gdt-dicom-gdt` starten und den Status kontrollieren.

</details>

## Update

**Von 1.2.2 auf 1.2.3** ist keine Änderung der TOML erforderlich. Ein eingetragener Wert für `grace_period` bleibt wirksam. Fehlt der Schlüssel, gilt jetzt `0` für die sofortige Rückgabe beim Abschluss. Für das bisherige Verhalten `grace_period = 10` in `[mpps]` eintragen. Dateien, die bereits in `pruefen/` liegen, werden beim Update nicht nachträglich eingelesen. Auch ältere Konfigurationen ab 1.0 bleiben lesbar. Die Option `--force-confold` behält lokal geänderte Einstellungen wie Samba-Pfade, Netzwerk, AE-Titel und Versandmodus bei.

Vor dem Update laufende Übertragungen abschließen und Konfiguration sowie lokalen Datenbestand konsistent sichern. In einer Untersuchungspause die neue Datei im Downloadordner installieren.

```sh
sudo apt -o Dpkg::Options::="--force-confold" install ./kienzle-gdt-dicom-gdt_1.2.3-1_all.deb
kienzle-gdt-dicom-gdt --version
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --check
systemctl is-active kienzle-gdt-dicom-gdt
```

**Achtung beim Update** · Einen aktiven Dienst startet das Paket neu. Der Neustart schließt den offenen Auftrag und übergibt verbliebene Aufnahmen über den GDT-Ausgang. Wartende Pakete bleiben erhalten. Ein gestoppter Dienst bleibt gestoppt. Erst der nächste Start löst den Abschluss aus. Die Samba-Einrichtung muss nicht erneut ausgeführt werden.

### Bisherige Werte mit neuen Kommentaren übernehmen

`--print-config` gibt die bisherigen Werte, fehlende Standardwerte und Kommentare zu allen 36 Optionen aus. Eigene Freitextkommentare bleiben in der Originaldatei. Immer in eine **neue** Datei schreiben, damit die Shell die Quelldatei nicht vor dem Lesen leert.

```sh
umask 077
entwurf=$(mktemp)
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --print-config > "$entwurf" &&
  kienzle-gdt-dicom-gdt --config "$entwurf" --check-config &&
  less "$entwurf"
```

Zum MPPS-Test den Entwurf mit `nano "$entwurf"` öffnen, unter `[storage]` den vorhandenen Wert auf `transfer_mode = "mpps"` ändern und speichern. Die Adressen und die Pfade mit der bisherigen Konfiguration vergleichen. Nach erfolgreicher Prüfung in derselben Shell übernehmen.

```sh
config=/etc/kienzle-gdt-dicom-gdt/config.toml
test -s "$entwurf" &&
  kienzle-gdt-dicom-gdt --config "$entwurf" --check-config &&
  sudo cp -a "$config" "$config.sicherung-$(date +%Y%m%d-%H%M%S)" &&
  sudo install -m 0644 "$entwurf" "$config" &&
  sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --check &&
  sudo systemctl restart kienzle-gdt-dicom-gdt
```

Alternativ in der alten TOML nur den Versandmodus ändern. Die Standardwerte aus `[mpps]` gelten auch ohne diesen Abschnitt. Für den Test das [MPPS-Ziel am M10](docs/zimmer-m10.md#mpps-einrichten-und-testen) ergänzen. Zum bisherigen Betrieb den vorherigen Versandmodus einstellen, den Dienst neu starten und das zusätzliche MPPS-Ziel am Gerät deaktivieren.

## Datenschutz und Betriebssicherheit

Der DICOM-Dienst verwendet keine TLS-Verschlüsselung. IP- und AE-Filter allein authentifizieren kein Gerät. Den Zugriff auf die DICOM-Ports und die Dateifreigabe auf vertrauenswürdige Systeme begrenzen. Ein unbefugter Schreibzugriff auf die Freigabe kann Aufträge und Ergebnisse verändern.

Datenbank, Dateinamen, Anlagen, Prüfordner, Archiv und Sicherungen können Patientendaten enthalten. Zugriffsrechte, Speicherplatz, Sicherungen und Löschfristen im Betrieb berücksichtigen. Auftragsmetadaten, Prüffälle und Archivdateien werden nicht automatisch gelöscht. Dieses Projekt dient dem Datenaustausch. Es ersetzt weder einen Befundungsviewer noch ein gesichertes Bildarchiv.

## Deinstallation

```sh
sudo systemctl disable --now kienzle-gdt-dicom-gdt
sudo apt remove kienzle-gdt-dicom-gdt
```

`sudo apt purge kienzle-gdt-dicom-gdt` entfernt zusätzlich die Paketkonfiguration. Nutzdaten, Archive, Austauschordner, Dienstkonto und eine eingerichtete Samba-Freigabe bleiben bestehen. Die T2med-Konfiguration und den Windows-Platzhalter bei Bedarf separat entfernen.

## Aus dem Quellcode bauen

Im Projektverzeichnis auf einem Debian- oder Ubuntu-System ausführen. Unter Python 3.10 zusätzlich `python3-tomli` installieren. Der Download der beiden Python-Pakete ist nur erforderlich, wenn die geprüften Wheels unter `vendor/` fehlen, etwa nach einem Git-Klon.

```sh
sudo apt install make dpkg-dev python3 python3-pil python3-numpy python3-av tzdata python3-pip
python3 -m pip download --only-binary=:all: --no-deps --require-hashes -r requirements-build.txt -d vendor
make deb
```

`make test` führt nur die Tests aus. `make deb` führt dieselben Tests aus und baut das Debian-Paket mit Prüfsumme unter `release/`. Die Tests verwenden synthetische Aufträge, temporäre Ordner und lokale DICOM-Verbindungen. Die Versionen und Prüfsummen von pydicom und pynetdicom stehen in [requirements-build.txt](requirements-build.txt).

## Lizenz

kienzle-gdt-dicom-gdt steht unter der [MIT-Lizenz](LICENSE). Copyright © 2026 Dr. Thomas Kienzle.

Für die mitgelieferten Bibliotheken pydicom und pynetdicom gelten die [Lizenzhinweise in THIRD_PARTY.txt](THIRD_PARTY.txt).

Das unveränderte Debian-Originalpaket 1.1.2-1 entstand vor der Lizenzfestlegung. Die MIT-Lizenz dieses Repositorys gilt auch für den darin enthaltenen Projektcode.

## Rückmeldungen

Für einen weiteren Eintrag in der Gerätetabelle helfen Hersteller, Modell, Firmwarestand, verwendete DICOM-Formate und das Ergebnis von Worklist-, Einzelbild- und Loopversand. Bei Fehlerberichten die Programmversion, die betroffene Betriebsart und die anonymisierte Fehlermeldung angeben. Keine echten GDT-Dateien, DICOM-Objekte, Zugangsdaten oder identifizierbaren Screenshots veröffentlichen.
