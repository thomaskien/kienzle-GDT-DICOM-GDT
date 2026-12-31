# Zimmer M10 · SonoSys Pro

Das M10 ist das Referenzgerät für die Worklist, den Empfang von Einzelbildern und Cine-Loops und die GDT-Rückgabe. Vor dem Einsatz die Zuordnung und Wiedergabe in der eigenen T2med-Installation mit Testdaten prüfen. Das [T2med-Geräteprofil](t2med.md) und das [Beispiel für Sofortversand](../README.md#praxisbeispiel-für-t2med) beschreiben die Gegenseite.

## Testprofil

1. Bisherige Einstellungen sichern und die DICOM-Warteschlange prüfen. Ein getrenntes Profil und einen Testpatienten verwenden. Bestehende Ziele für die Patientenversorgung beibehalten.
2. Unter **Setup → DICOM → DICOM Service** zwei Ziele mit der im Gerätenetz erreichbaren IPv4-Adresse des Linux-Servers anlegen. Die Adresse `127.0.0.1` erreicht immer das Gerät selbst.
3. Für **Worklist** den AE-Titel `KIENZLE_WL` und Port `11112` wählen. Für **Storage** den AE-Titel `KIENZLE_STORE` und Port `11113` eintragen. Das sind die Standardwerte für die Erstinstallation. Bei einem Update die bisher konfigurierten AE-Titel beibehalten, beispielsweise `KIENZLE_ST` für Storage. An beiden Zielen **Prüfen** bzw. **Verify** ausführen. Die Verbindungskontrolle prüft noch keinen Bildtransfer.
4. Der lokale AE-Titel des M10 gehört in `device_ae`, falls die Zulassung auf einen Titel begrenzt werden soll. Bei leerem Wert verwendet die Worklist den aufrufenden AE-Titel. Als Bildformat für den Ersttest unkomprimierte 8-Bit-Einzelbilder wählen.
5. Mit einem Testauftrag unter **Patient → WorkList** nach dem heutigen Datum und Modalität US suchen. Den vorhandenen Auftrag übernehmen, damit Studien-UID und Patienten-ID erhalten bleiben. Die genaue Menübezeichnung hängt vom Gerätestand ab.

## Port 11113 und Cine-Loops prüfen

Bei der beobachteten Verbindungsprüfung bot das M10 vier DICOM-Dienste gemeinsam an. Der Dienst unterstützt seit Version 1.1 Verification, Ultrasound Image Storage, Ultrasound Multi-frame Image Storage und Secondary Capture Image Storage. Ein erfolgreicher Ping allein bestätigt die DICOM-Verbindung noch nicht.

1. Mit `sudo journalctl -u kienzle-gdt-dicom-gdt -f` das Dienstprotokoll öffnen. Am M10 beide Ziele prüfen. Bei Problemen die AE-Titel mit `kienzle-gdt-dicom-gdt --check-config` vergleichen. Die Ziel-IP, das zugelassene Quellnetz und die beiden TCP-Ports kontrollieren.
2. Zwei Einzelbilder und einen kurzen Ultraschall-Loop mit einem Testphantom aufnehmen. Den Loop als DICOM Ultrasound Multi-frame senden. Die Anwendung verarbeitet unkomprimierte Bilder, JPEG Baseline und RLE. Direkt eingebettete MPEG-Videos werden nicht verarbeitet.
3. Den Status in der Gerätewarteschlange und die STORE-Meldungen kontrollieren. Bei `end_exam` nach Ablauf des Zeitlimits die GDT mit zwei PNG-Anlagen und einer MP4 in der T2med-Testakte prüfen. Die MP4 öffnen und Bewegung, Bildfolge und Dauer mit dem M10 vergleichen.

## Versandart

| TOML-Modus | Einstellung am M10 |
| --- | --- |
| `end_exam` | Unter den lokalen DICOM-Speichereinstellungen **Send at end of exam** aktivieren. Den separaten Sofortversand beim Speichern abschalten. |
| `immediate` | Unter **System Settings → General → Save** den Einzelbildversand **Send image to DICOM storage** und für Loops **Send cine to DICOM storage** aktivieren. Einen zweiten automatischen Versand am Untersuchungsende vermeiden. |

Ein Einzelbild kann auch manuell versandt werden. Unter **Patient → Patient List → DICOM Queue** den Status kontrollieren. Fehlgeschlagene Übertragungen zuerst klären. Die Anwendung hält nur einen aktiven Auftrag, kann aber neue Bilder zu einer bereits geschlossenen Studie über deren UID zuordnen.

Siehe [Zimmer-Handbuch, lokale DICOM-Einstellungen](https://zimmer.de/wp-content/uploads/2020/10/DE_10105019_GA_SonoSys_Pro_V1_0720.pdf#page=60) und [Bildversand in Abschnitt 11.2](https://zimmer.de/wp-content/uploads/2020/10/DE_10105019_GA_SonoSys_Pro_V1_0720.pdf#page=118).

## Dokumentation der Abnahme

Für Screenshots der beiden Dienste, des Versandmodus oder der Worklist ausschließlich synthetische Testdaten verwenden. Keine echten Namen, Patienten-IDs, Netzadressen oder Gerätekennungen veröffentlichen.
