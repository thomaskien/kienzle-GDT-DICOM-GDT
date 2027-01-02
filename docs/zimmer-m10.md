# Zimmer M10 · SonoSys Pro

Das M10 ist das Referenzgerät für die Worklist, den Empfang von Einzelbildern und Cine-Loops und die GDT-Rückgabe. Vor dem Einsatz die Zuordnung und Wiedergabe in der eigenen T2med-Installation mit Testdaten prüfen. Das [T2med-Geräteprofil](t2med.md) und das [Beispiel für Sofortversand](../README.md#praxisbeispiel-für-t2med) beschreiben die Gegenseite.

## Testprofil

1. Bisherige Einstellungen sichern und die DICOM-Warteschlange prüfen. Ein getrenntes Profil und einen Testpatienten verwenden. Bestehende Ziele für die Patientenversorgung beibehalten.
2. Unter **Setup → DICOM → DICOM Service** zwei Ziele mit der im Gerätenetz erreichbaren IPv4-Adresse des Linux-Servers anlegen. Die Adresse `127.0.0.1` erreicht immer das Gerät selbst.
3. Für **Worklist** den AE-Titel `KIENZLE_WL` und Port `11112` wählen. Für **Storage** den AE-Titel `KIENZLE_STORE` und Port `11113` eintragen. Das sind die Standardwerte für die Erstinstallation. Bei einem Update die bisher konfigurierten AE-Titel beibehalten, beispielsweise `KIENZLE_ST` für Storage. An beiden Zielen **Prüfen** bzw. **Verify** ausführen. Die Verbindungskontrolle prüft noch keinen Bildtransfer.
4. Der lokale AE-Titel des M10 gehört in `device_ae`, falls die Zulassung auf einen Titel begrenzt werden soll. Bei leerem Wert verwendet die Worklist den aufrufenden AE-Titel. Als Bildformat für den Ersttest unkomprimierte 8-Bit-Einzelbilder wählen.
5. Mit einem Testauftrag unter **Patient → WorkList** nach dem heutigen Datum und Modalität US suchen. Den vorhandenen Auftrag übernehmen, damit Studien-UID und Patienten-ID erhalten bleiben. Die genaue Menübezeichnung hängt vom Gerätestand ab.

## MPPS einrichten und testen

MPPS steht für *Modality Performed Procedure Step*. Ab Version 1.2 kann das M10 neben den Bildern den Beginn und den Abschluss einer Untersuchung melden. Die Schritte orientieren sich an der [MPPS-Konfiguration im Zimmer-Handbuch](https://zimmer.de/wp-content/uploads/2020/10/DE_10105019_GA_SonoSys_Pro_V1_0720.pdf#page=56) und an [Abschnitt 11.6 zum Untersuchungsablauf](https://zimmer.de/wp-content/uploads/2020/10/DE_10105019_GA_SonoSys_Pro_V1_0720.pdf#page=122). Den tatsächlichen Ablauf mit der installierten Geräteversion noch prüfen.

1. Am Server in `[storage]` den Modus `transfer_mode = "mpps"` setzen. Mit `kienzle-gdt-dicom-gdt --check-config` kontrollieren und mit `sudo systemctl restart kienzle-gdt-dicom-gdt` neu starten. Die bisherigen Worklist- und Storage-Ziele bleiben bestehen.
2. Unter den DICOM-Diensten des M10 einen **MPPS-Server** mit derselben Server-IP, AE-Titel `KIENZLE_MPPS` und TCP-Port `11114` eintragen. Das passende **Storage-Ziel** zuordnen und die Verbindung prüfen. Eigene Werte aus `[mpps]` gehen vor.
3. Für den ersten Versuch Bilder und Loops bereits beim Speichern an Storage senden. Den automatischen Zweitversand am Ende deaktivieren. So kann der Dienst große Loops schon während der Untersuchung verarbeiten.
4. Das Protokoll mit `sudo kienzle-gdt-dicom-gdt --monitor` verfolgen. Einen T2med-Testauftrag aus der Worklist übernehmen. Auf `MPPS · IN PROGRESS` achten. Zwei Bilder und einen Loop speichern. Die drei STORE-Meldungen prüfen. Vor Abschluss sollte noch kein GDT-Import erfolgen.
5. Mit **End Exam** abschließen und auf `MPPS · COMPLETED` achten. Bei `[mpps] grace_period = 0` wird das Paket sofort zur Übergabe bereitgestellt. Mit einem positiven Wert den Nachlauf ab der letzten neuen Aufnahme und der Abschlussmeldung abwarten. In der [T2med-Testakte](t2med.md#gebündelte-rückgabe-mit-mpps) einen Import mit zwei PNGs und einer MP4 prüfen. MPPS-Bildverweise werden ab 1.2.1 ignoriert. Für langsamere Übertragungen den Nachlauf in `[mpps]` mit `grace_period` verlängern.
6. Als gesonderten Test einen neuen Auftrag bei noch offener Untersuchung anfordern. Die neue Worklist muss sofort stimmen. Die Rückgabe des vorherigen Auftrags muss bei dessen Testperson bleiben. Bei **Discontinue** werden vorhandene Anlagen ebenfalls gebündelt übergeben und eine Warnung protokolliert.

**Leere Worklist um Mitternacht** · Das Auftragsdatum richtet sich nach `[gdt] practice_timezone`, standardmäßig `Europe/Berlin`. Bei einem Auftrag von gestern die Suche auf gestern und heute erweitern. Ein Neustart ab 1.2.2 schließt den offenen Auftrag ab.

**End Exam** · Das M10 kann neben den Bildverweisen einen Eintrag ohne Bildkennung senden. Seit 1.2.1 zählt für die Rückgabe, was der Dienst per C-STORE zur Untersuchung angenommen hat. Ab 1.2.2 bestätigt der Dienst MPPS immer mit 0000. Bei ignorierten Meldungen zeigt der Monitor die Operation, den internen Statuscode und den Grund. Bei `0112` den erfolgreichen Start prüfen, bei `0124` die Absender-IP und den AE-Titel von Start und Abschluss vergleichen.

**Fehlersuche** · Fehlt die Startmeldung, die DICOM-Warteschlange am M10, die Zuordnung zum Storage-Ziel, den aufrufenden AE und die Übernahme aus der Worklist kontrollieren. Für den Start erwartet der Dienst einen Schritt mit identischer Studien-UID und die passende Patienten-ID. Ein neuer Auftrag oder 30 Minuten Inaktivität lösen die Rückgabe auch ohne MPPS-Meldung aus. Ein erfolgreicher Import allein belegt deshalb noch keine MPPS-Verbindung.

**Nachlieferung testen** · Nach dem ersten Paket eine weitere, bisher ungesendete Testaufnahme derselben Untersuchung übertragen. Bei passender Studien-UID und Patienten-ID muss der Monitor `Nachlieferung` anzeigen. In T2med die einzelne neue Anlage in der ursprünglichen Testakte prüfen. Das erneute Senden derselben Aufnahme dient nur zur Duplikatprüfung. Ein weiterer MPPS-Abschluss ist nicht erforderlich. Ein neuer GDT-Auftrag erhält eine neue Studien-UID. [Alle Fristen und Ausnahmen](../README.md#mpps-am-m10)

## Port 11113 und Cine-Loops prüfen

Bei der beobachteten Verbindungsprüfung bot das M10 vier DICOM-Dienste gemeinsam an. Der Dienst unterstützt seit Version 1.1 Verification, Ultrasound Image Storage, Ultrasound Multi-frame Image Storage und Secondary Capture Image Storage. Ein erfolgreicher Ping allein bestätigt die DICOM-Verbindung noch nicht.

1. Mit `sudo kienzle-gdt-dicom-gdt --monitor` das Dienstprotokoll öffnen. Am M10 beide Ziele prüfen. Bei Problemen die AE-Titel mit `kienzle-gdt-dicom-gdt --check-config` vergleichen. Die Ziel-IP, das zugelassene Quellnetz und die beiden TCP-Ports kontrollieren.
2. Zwei Einzelbilder und einen kurzen Ultraschall-Loop mit einem Testphantom aufnehmen. Den Loop als DICOM Ultrasound Multi-frame senden. Die Anwendung verarbeitet unkomprimierte Bilder, JPEG Baseline und RLE. Direkt eingebettete MPEG-Videos werden nicht verarbeitet.
3. Den Status in der Gerätewarteschlange und die STORE-Meldungen kontrollieren. Bei `end_exam` nach Ablauf des Zeitlimits die GDT mit zwei PNG-Anlagen und einer MP4 in der T2med-Testakte prüfen. Die MP4 öffnen und Bewegung, Bildfolge und Dauer mit dem M10 vergleichen.

## Versandart

| TOML-Modus | Einstellung am M10 |
| --- | --- |
| `mpps` | Bilder und Loops beim Speichern senden und den zusätzlichen MPPS-Dienst verknüpfen. Der Server bündelt die Rückgabe. |
| `end_exam` | Unter den lokalen DICOM-Speichereinstellungen **Send at end of exam** aktivieren. Den separaten Sofortversand beim Speichern abschalten. |
| `immediate` | Unter **System Settings → General → Save** den Einzelbildversand **Send image to DICOM storage** und für Loops **Send cine to DICOM storage** aktivieren. Einen zweiten automatischen Versand am Untersuchungsende vermeiden. |

Ein Einzelbild kann auch manuell versandt werden. Unter **Patient → Patient List → DICOM Queue** den Status kontrollieren. Fehlgeschlagene Übertragungen zuerst klären. Die Anwendung hält nur einen aktiven Auftrag, kann aber neue Bilder zu einer bereits geschlossenen Studie über deren UID zuordnen.

Siehe [Zimmer-Handbuch, lokale DICOM-Einstellungen](https://zimmer.de/wp-content/uploads/2020/10/DE_10105019_GA_SonoSys_Pro_V1_0720.pdf#page=60) und [Bildversand in Abschnitt 11.2](https://zimmer.de/wp-content/uploads/2020/10/DE_10105019_GA_SonoSys_Pro_V1_0720.pdf#page=118).

## Dokumentation der Abnahme

Für Screenshots der DICOM-Dienste, des Versandmodus oder der Worklist ausschließlich synthetische Testdaten verwenden. Keine echten Namen, Patienten-IDs, Netzadressen oder Gerätekennungen veröffentlichen.
