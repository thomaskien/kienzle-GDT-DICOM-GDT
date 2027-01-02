# T2med · GDT 2.1

## Geräteprofil importieren

Im Projektordner liegen das [T2med-Profil für Sono](../GDTGeraet_Sono_Konfiguration.json) und der [Windows-Platzhalter](../dummy.bat). Das JSON ist eine Gerätekonfiguration für T2med. Die Betriebsart des Linux-Dienstes wird separat in `/etc/kienzle-gdt-dicom-gdt/config.toml` eingestellt.

1. Vorhandene Geräteprofile sichern. Auf jedem Windows-Arbeitsplatz `dummy.bat` nach `C:\dummy.bat` kopieren. Der Programmeintrag im JSON verweist auf diesen Pfad. Die Datei enthält ausschließlich `exit`. Sie braucht weder Parameter noch Zugriff auf GDT-Dateien.
2. Unter **Hauptmenü → Geräte verwalten** die JSON-Datei als Gerät importieren. Für den ersten Test das Profil `Sono` einer Teststation zuordnen und die unten aufgeführten Werte prüfen. Den ursprünglichen Gerätenamen und die Einstellungen bestehender produktiver Profile beibehalten.
3. Die Beispieldatei verwendet `S:\export` und `S:\import`. Für diese Zuordnung muss `S:` am jeweiligen Arbeitsplatz auf die Freigabe zeigen. Alternativ die Stationspfade auf die UNC-Pfade aus der Tabelle umstellen. Die Batchdatei stellt keine Laufwerksverbindung her.
4. Das Profil aktiviert die Übernahme von Dokumenten, Inhaltsbeschreibung und Zeitpunkt sowie einen einzeiligen Kurzeintrag. Auch die Annahme ohne Messauftrag ist eingeschaltet. Vor dem Einsatz die Zuordnungsregeln prüfen und mit fiktiven Daten testen.

Die internen Zahlenwerte im T2med-Export sind anwendungsspezifisch. In der Linux-TOML steht unter `[gdt]` für den Neuaufruf direkt `satzart = 6302`. Den internen JSON-Wert für `satzart` dort nicht übernehmen. Das [Praxisbeispiel](../README.md#praxisbeispiel-für-t2med) zeigt die Textoption `each` und den Sofortversand `immediate`.

| Einstellung | Beispiel für das mitgelieferte Profil |
| --- | --- |
| Absender der Praxissoftware | `T2MED_PX` |
| Kennung des Geräts | `DS_ID` |
| Verfahren | `SONO00` |
| Zeichensatz | `2`, CP437 |
| Export aus T2med | `\\SERVER\kienzleDICOM\export\sonoexpo.gdt` |
| Import in T2med | `\\SERVER\kienzleDICOM\import\sonoimpo.gdt` |
| Satzart für neue Messungen | `6302` |
| Ergebnis | `6310` mit PNG- und/oder MP4-Anlagen |

T2med und der Dienst müssen dieselben Dateien sehen. Windows verwendet den UNC-Pfad. Bei der [integrierten Samba-Einrichtung](samba.md) nutzt Linux die Ordner unter `/srv/samba/kienzleDICOM/` direkt. In diesem Fall den nächsten Abschnitt überspringen. Ein bisher nur lokal beschriebener Windows-Ordner wie `C:\gdt\export` muss für die Teststation auf die gemeinsame Freigabe umgestellt werden.

## Mount bei einem externen Dateiserver

Beispiel für einen bestehenden SMB-3-Server. Server, Freigabe, UID und GID an die Installation anpassen. Die lokale UID und GID des Dienstkontos zeigt `id kienzle-gdt-dicom-gdt`. Die Datei `/etc/samba/kienzle.credentials` muss vorab außerhalb des Projekts mit restriktiven Rechten für root eingerichtet sein. Das SMB-Konto benötigt die passenden Serverrechte.

```sh
sudo install -d -m 0750 /mnt/gdt
sudo mount -t cifs //SERVER/kienzleDICOM /mnt/gdt \
  -o "credentials=/etc/samba/kienzle.credentials,vers=3.0,uid=$(id -u kienzle-gdt-dicom-gdt),gid=$(id -g kienzle-gdt-dicom-gdt),file_mode=0600,dir_mode=0700,nosuid,nodev,noexec"
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --check
```

Für einen dauerhaften Betrieb den Netzwerk-Mount über die vorhandene Systemverwaltung beim Start bereitstellen. Der Dienst übernimmt keine SMB-Anmeldung. Die Ordner `export` und `import` müssen auf der Freigabe existieren. Bei einer Trennung das Journal und den tatsächlichen Mount kontrollieren.

## Profil und Rückgabe prüfen

1. Einen synthetischen Auftrag mit **Messung** erzeugen. Feld `8000` der Datei muss zur TOML passen. Bei einem Wiederaufruf `satzart = 6311` setzen, wenn genau diese Bedienhandlung als Auslöser gewünscht ist. Die Anwendung öffnet kein historisches Bild.
2. Das Profil prüft die Felder `8100` (Gesamtlänge), `8315`, `8316`, `9218`, `3000`, `3101`, `3102`, `3103` und `8402`. Feld `3110` wird ausgewertet, falls angegeben. Zeichensätze `1` (ASCII), `2` (CP437, Standard) und `3` (CP1252) sind lesbar. Zeilen enden mit CRLF, die Längen zählen Bytes inklusive CRLF.
3. Der Dienst vertauscht für die Rückgabe die beiden GDT-Kennungen. Je nach Einstellung schreibt er den Befundtext in `6220`. Jede Anlage verwendet die Felder `6302` (laufende Nummer), `6303` (PNG oder MP4), `6304` (Beschreibung) und `6305` (relativer Dateiname). Die Feldkennung `6302` im Ergebnis ist unabhängig vom Wert der Satzart in Feld `8000`. Die Aufnahmezeit wird aus DICOM Study Date und Study Time übernommen, ersatzweise aus der Empfangszeit.
4. In T2med **Anhänge übernehmen** aktivieren. Bei fehlender Zuordnung auch **Externe Aufträge** prüfen. In der Testakte Stammdaten, Datum und Uhrzeit kontrollieren. Alle PNGs öffnen und die MP4 vollständig abspielen. Die Anzeige eines einzelnen Vorschaubilds bestätigt die Videowiedergabe noch nicht. Bei `immediate` explizit testen, ob die Station mehrere Antworten für denselben Messauftrag verarbeitet. Vor dem Löschen von PNG- und MP4-Dateien prüfen, ob T2med die Anlagen kopiert oder noch auf die Dateien verweist.
5. Erst nach bestätigter Übernahme der Testbilder weitere Fälle prüfen. Das Entfernen der GDT durch T2med ist nur eine beobachtete Abholung.

## Gebündelte Rückgabe mit MPPS

Das T2med-Geräteprofil kann unverändert bleiben. Für den [Test mit dem M10](zimmer-m10.md#mpps-einrichten-und-testen) in der Testakte einen Auftrag anlegen und zwei Bilder sowie einen Loop aufnehmen. Bis zum Abschluss sollte in der Akte kein Einzelimport erscheinen.

Nach Abschluss und Nachlauf soll **eine GDT 6310 mit drei Anlagen** eintreffen. Das Feld `6220` enthält den gemeinsamen Befundtext. Jede Anlage hat einen eigenen Satz der Felder `6302` bis `6305`. Beide Bilder und die ganze MP4 öffnen. T2med kann die Anlagen getrennt darstellen. Die Anzahl der Vorschaubilder sagt nichts über die Anzahl der GDT-Dateien aus. Zur Kontrolle im Dienstprotokoll nach einer Paketnummer mit `publishing`, `waiting` und `collected` suchen.

Auch bei Abbruch werden die vorhandenen Anlagen nach dem Nachlauf übergeben. Seit 1.2.1 wartet der Dienst nicht auf weitere in MPPS erwähnte Aufnahmen. Warnungen im Dienstprotokoll, die Gerätewarteschlange und den Ordner `pruefen/` kontrollieren.

### Nachlieferung ab 1.2.3 prüfen

Nach der ersten GDT mit drei Anlagen eine vierte, noch nicht übertragene Aufnahme derselben Studie senden. In der Testakte muss eine weitere GDT mit dem Text `Nachlieferung` in `6220` und genau einer neuen Anlage ankommen. Bei einem Bild endet der Titel in `6304` auf `Bild 4`, bei einem Loop auf `Loop 4`. Der Anlagenindex `6302` beginnt in der neuen GDT bei `000001`. Die Felder `6200` und `6201` behalten Datum und Uhrzeit der ersten GDT. Die ersten drei Anlagen dürfen kein zweites Mal erscheinen.

Auch nach einem Wechsel der Worklist die Zuordnung in beiden Testakten prüfen. T2med muss mehrere Rückgaben für dieselbe Untersuchung verarbeiten können. Solange die erste GDT im Importordner liegt, wartet die Nachlieferung im Dienst.

## Sofortversand ab 1.1.2 prüfen

1. Einen neuen Testauftrag anlegen und zwei Einzelbilder sowie einen Loop senden. In der Testakte alle drei Anlagen öffnen. Auch beim zweiten und dritten Import die Zuordnung prüfen.
2. Feld `6220` enthält `Sonografie TT.MM.JJJJ HH:MM Uhr automatischer Bildimport` bei `"first"` einmal und bei `"each"` in jeder Rückgabe. Feld `6304` enthält für jede Aufnahme den vollständigen Titel mit Untersuchungstermin, z. B. `Sonografie 30.12.2026 17:04 Uhr Bild 1`, danach dieselbe Zeitangabe mit `Bild 2` und `Loop 3`. Die Nummer folgt der Empfangsreihenfolge. Der interne Anlagenindex `6302` bleibt bei einer einzelnen Anlage je GDT auf `000001`.
3. Der leere Messwertblock mit `8410`, `8411`, `8432` und `8439` entfällt bei `"first"` und `"each"`. Die ursprüngliche Studienzeit bleibt in `6200` und `6201`. Für den Überschriftentext zählt die Auftragsannahme in `practice_timezone`. Siehe [GDT 2.1, Satzart 6310](https://www.qms-standards.de/files/GDT_2_1_0501_english.pdf#page=22).
4. Erfordert die T2med-Konfiguration zu jeder Anlage einen Text, unter `[gdt]` den Wert `immediate_text = "each"` setzen. Für die vorherige vollständige Ausgabe `"classic"` verwenden. Nach jeder Änderung den Dienst neu starten und einen neuen Testauftrag verwenden. Ungeklärte Importe vor einem erneuten Versand prüfen.

### Beispiel aus einer T2med-Testakte

Im Ausschnitt sind die Bilder 3 bis 6 derselben Untersuchung zu sehen. Der grüne Anhangstitel (Feld `6304`) enthält jeweils die nächste Bildnummer. Darunter erscheint bei jeder Aufnahme derselbe Befundtext (Feld `6220`). Das entspricht dem [Sofortversand mit `immediate_text = "each"`](../README.md#praxisbeispiel-für-t2med).

![T2med-Testakte mit den Bildern 3 bis 6 und dem wiederholten Text „Sonografie 30.12.2026 17:30 Uhr automatischer Bildimport“](screenshots/t2med/sofortversand.png)

Weitere Hinweise gibt die [T2med-Hilfe zur Geräteanbindung über GDT](https://hilfe.t2med.de/schnittstellen/geraeteanbindung-ueber-gdt/).
