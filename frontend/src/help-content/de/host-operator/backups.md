---
title: Den Server sichern und wiederherstellen
summary: Verschlüsselte Archive, der Zeitplan, Wiederherstellungsübungen und eine vollständige Wiederherstellung auf dem Server.
order: 30
keywords: Sicherung, Backup, Wiederherstellung, verschlüsseltes Archiv, age-Schlüssel, Übung, Zeitplan, Recovery-Launcher, Backup importieren, Notfallwiederherstellung, backup, restore, encrypted archive, age key, drill, schedule, recovery launcher, import backup, disaster recovery
---
## So sind Sicherungen geschützt

Archive werden für den Sicherungsschlüssel der Plattform verschlüsselt. Bewahre die private Hälfte dieses Schlüssels nicht auf dem Server auf: Wer sie besitzt, kann jede Sicherung lesen. Archive einzelner Spaces verwenden zusätzlich den eigenen Wiederherstellungsschlüssel dieses Servers.

## Der Zeitplan

Lege in der Konsole unter **Sicherung & Wiederherstellung** die **Tägliche Vollsicherung** fest. Außerdem erhält jeder Space nachts eine eigene Sicherung.

## Wiederherstellungsübungen

Space Works stellt regelmäßig die Sicherung eines Space in einer Wegwerf-Datenbank wieder her, um zu beweisen, dass sie funktioniert (standardmäßig jeden Space alle sieben Tage). Fehlschläge werden per E-Mail an Superadmins gemeldet. Ein Intervall von 0 schaltet die Übungen aus.

![Screenshot: Sicherungsschlüssel, Übungen und Hinweise in /control/](screenshot:op-drills)

## Eine vollständige Wiederherstellung

1. Der Superadmin fordert die Wiederherstellung in der Konsole an.
2. Führe auf dem Server den Launcher aus, der root gehört, mit dem vollständigen, aufgelösten Pfad zum Installationsverzeichnis und der ID der Wiederherstellung: `sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py restore "<install-dir>" <restore-uuid>`.
3. Für ein heruntergeladenes Archiv importierst du es und startest stattdessen seine Wiederherstellung: `sudo python3 -I /usr/local/lib/spaceworks/recovery/run.py import-backup "<install-dir>" <archive.tar.age> <superadmin-username> [expected-sha256]`.
4. Der Launcher stellt zuerst die Datenbank wieder her, danach die gespeicherten Dateien.

Um einen einzelnen Space aus einem Archiv der gesamten Plattform herauszulösen, entschlüsselst du es abseits des Servers und extrahierst den Wiederherstellungspunkt dieses Space.

Sichere `.env` separat: Ohne ihre Schlüssel lassen sich wiederhergestellte Daten nicht lesen.

> **Wer das tun kann:** die Host-Betreiber:innen, bei den Schritten in der App zusammen mit dem Plattform-Superadmin.
