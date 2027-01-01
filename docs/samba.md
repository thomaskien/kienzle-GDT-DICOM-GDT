# Eine Samba-Freigabe für T2med und kienzle-gdt-dicom-gdt 1.2.2

Der Linux-Rechner stellt die Freigabe `kienzleDICOM` bereit. T2med greift über SMB darauf zu. Der GDT-Dienst verwendet die beiden Ordner direkt auf der lokalen Festplatte. Ein CIFS-Mount entfällt.

**Gäste aus allen Netzen, die den SMB-Server erreichen, können die GDT-Dateien, Bilder und Videos ohne Passwort lesen, verändern und löschen.** Auch falsche Aufträge und manipulierte Rückgaben sind möglich. Nur in einem isolierten, vertrauenswürdigen Netz einsetzen. Für den Betrieb mit echten Patientendaten sind persönliche oder dedizierte Konten und eng begrenzte Rechte zu empfehlen. Die Einrichtung zunächst mit erfundenen Testdaten prüfen.

## Update

Eine vorhandene Freigabe und ihre Berechtigungen bleiben beim [Paketupdate](../README.md#update) erhalten. Die folgenden Schritte sind nur für eine neue oder bewusst umzustellende Gastfreigabe vorgesehen.

## Installation

Auf dem Debian- oder Ubuntu-Server mit systemd ausführen, auf dem der GDT-Dienst laufen soll. Vorausgesetzt werden ein eigenständiger Samba-Server oder eine Neuinstallation, Python ab 3.10 über die Paketquellen und bei fehlenden Paketen Zugang zu den APT-Quellen. Vor dem Wechsel alle laufenden Übergaben abschließen, den bisherigen Export von T2med pausieren und prüfen, dass in den alten Ordnern keine Aufträge oder Ergebnisse mehr warten. Alte Dateien werden weder verschoben noch gelöscht.

Die Samba-Einrichtung ist ab 1.1 als `/usr/sbin/kienzle-dicom-samba` im Debian-Paket enthalten. Für die Erstinstallation im Verzeichnis der `.deb`-Datei ausführen. Ist Version 1.1 oder neuer bereits installiert, genügt für die erstmalige Samba-Einrichtung die zweite Zeile.

```bash
sudo apt -o Dpkg::Options::="--force-confold" install ./kienzle-gdt-dicom-gdt_1.2.2-1_all.deb
sudo kienzle-dicom-samba
```

- Die Freigabe setzt keinen eigenen Netzfilter. Bestehende serverweite Samba-Regeln, Netzgrenzen und die Firewall gelten weiterhin. Die Windows-Rechner müssen den Linux-Server über TCP 445 erreichen können. SMB darf nicht aus dem Internet erreichbar sein.
- Das Skript installiert fehlende Pakete `samba`, `samba-common-bin` und `smbclient` per APT. Anschließend prüft es die Konfiguration, aktiviert `smbd` und lädt Änderungen. Bei einer Erstinstallation bleibt der GDT-Dienst bis zur Konfiguration von DICOM ausgeschaltet.

## Pfade in T2med

`SERVER` durch den Namen oder die IP des Linux-Servers ersetzen. Diese Zuordnung gilt für die mitgelieferten Dateinamen.

| Richtung | Pfad in T2med | Lokaler Linux-Ordner |
| --- | --- | --- |
| T2med exportiert den Auftrag | `\\SERVER\kienzleDICOM\export\sonoexpo.gdt` | `/srv/samba/kienzleDICOM/export` |
| T2med importiert das Ergebnis | `\\SERVER\kienzleDICOM\import\sonoimpo.gdt` | `/srv/samba/kienzleDICOM/import` |

Die PNG- und MP4-Anlagen liegen neben `sonoimpo.gdt`. Die Rückgabe-GDT erst nach erfolgreicher Übernahme von T2med entfernen lassen. Die Anlagen können länger im Ordner liegen. Vor einer Löschung prüfen, ob T2med die Anlagen kopiert oder noch auf die Dateien verweist.

Das Skript ändert in `/etc/kienzle-gdt-dicom-gdt/config.toml` die drei Pfade in `[gdt]` automatisch. Ein vorhandener Wert für `satzart`, eigene Dateinamen, Zeitlimits und DICOM-Einstellungen bleiben erhalten.

```toml
[gdt]
mountpoint = ""
input_directory = "/srv/samba/kienzleDICOM/export"
output_directory = "/srv/samba/kienzleDICOM/import"
```

## Prüfen und starten

```bash
sudo testparm -s
systemctl is-active smbd
smbclient //127.0.0.1/kienzleDICOM -N -U '%' -c 'ls'
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --check
sudoedit /etc/kienzle-gdt-dicom-gdt/config.toml
```

Für das Zimmer M10 unter `[dicom]` die lokale Adresse des Linux-Servers als `bind_ip` und die IP des M10 mit `/32` oder sein Teilnetz als `allowed_network` setzen. Die Voreinstellung lauscht nur lokal. Der DICOM-Dienst akzeptiert hier genau ein IPv4-Netz. Diese Einstellung gilt ausschließlich für DICOM. Für Samba gibt es keine Netzliste. Worklist und Bildannahme nutzen standardmäßig `KIENZLE_WL` auf Port 11112 und `KIENZLE_STORE` auf Port 11113. Nur im Modus `mpps` kommt `KIENZLE_MPPS` auf Port 11114 hinzu. Siehe [MPPS am M10](zimmer-m10.md#mpps-einrichten-und-testen).

```bash
sudo -u kienzle-gdt-dicom-gdt kienzle-gdt-dicom-gdt --check
sudo systemctl enable --now kienzle-gdt-dicom-gdt
systemctl status kienzle-gdt-dicom-gdt
```

Nach manuellen TOML-Änderungen an einem bereits laufenden Dienst `sudo systemctl restart kienzle-gdt-dicom-gdt` verwenden. Von einem Windows-PC im Praxisnetz zunächst `\\SERVER\kienzleDICOM` öffnen und mit einer leeren Textdatei in beiden Unterordnern Schreiben, Lesen und Löschen prüfen. Anschließend einen synthetischen Auftrag mit Bildern vollständig bis in eine T2med-Testakte verfolgen.

Windows kann Gastanmeldungen durch die geltenden SMB-Richtlinien blockieren, auch wenn der Linux-Test erfolgreich war. Bei einer Sperre ein authentifiziertes SMB-Konto mit entsprechend konfigurierter Freigabe verwenden. Das Skript ändert keine Windows-Richtlinien. Siehe [Microsoft zu Gastanmeldungen über SMB](https://learn.microsoft.com/de-de/windows-server/storage/file-server/enable-insecure-guest-logons-smb2-and-smb3).

## Änderungen und Rückkehr zur vorherigen Konfiguration

- Das Skript verwaltet einen markierten Abschnitt in `/etc/samba/smb.conf`. Eine fremde Freigabe gleichen Namens wird abgelehnt. Falls erforderlich setzt es global `map to guest = Bad User`, damit unbekannte Benutzernamen als Gast behandelt werden. Das kann die Anmeldung an anderen Gastfreigaben beeinflussen. Bei abweichender Einstellung und bereits konfigurierten Gastfreigaben bricht es deshalb ab.
- Die Freigabe verwendet das Dienstkonto `kienzle-gdt-dicom-gdt` für Dateizugriffe. Der Stamm gehört root, die Unterordner dem Dienstkonto. Datenbank, Prüfordner und Archiv liegen außerhalb der Freigabe. Keine weiteren Daten dort ablegen.
- Vor Änderungen werden `smb.conf` und `config.toml` in einem neuen Verzeichnis unter `/var/backups/kienzleDICOM-*` gesichert. Den ausgegebenen Pfad aufbewahren. Beim Pfadwechsel wird ein laufender GDT-Dienst kurz angehalten und die Datenbank auf offene Aufträge und ausstehende Rückgaben geprüft. Bei einem Fehler während der Umstellung versucht das Skript, die ursprünglichen Dateien und den vorherigen Laufzustand wiederherzustellen. Installierte Pakete und angelegte Verzeichnisse bleiben erhalten.
- Für eine spätere Rückkehr zuerst Übergaben abschließen, den GDT-Dienst anhalten und T2med pausieren. Die beiden gesicherten Dateien mit der aktuellen Konfiguration vergleichen und die gewünschten Änderungen mit root-Rechten zurücknehmen. `sudo testparm -s` und den GDT-Zugriff auf die früheren Ordner prüfen, dann `sudo systemctl reload smbd` ausführen und den GDT-Dienst bei Bedarf wieder starten. T2med auf dieselben Pfade umstellen. Die Paketentfernung allein entfernt die Samba-Freigabe nicht.

Weitere Hinweise stehen im [Samba-Handbuch](https://www.samba.org/samba/docs/current/man-html/smb.conf.5.html) und in der [Ubuntu-Anleitung zu Samba](https://ubuntu.com/server/docs/how-to/samba/file-server/).
