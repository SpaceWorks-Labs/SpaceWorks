---
title: Berichte, gespeicherte Ansichten und das Audit-Protokoll
summary: Führe Berichte aus und plane sie, speichere die Ansichten, die du nutzt, und finde heraus, wer was getan hat.
order: 95
keywords: Berichte, Analysen, Export, CSV, XLSX, Zeitplan, gespeicherte Ansichten, Audit-Protokoll, Verlauf, wer hat was getan, reports, analytics, export, csv, xlsx, schedule, saved views, audit log, history, who did what
actions: view_audit, view_finance, manage_machines, manage_events, manage_bookings, manage_printing
---
## Einen Bericht ausführen

1. Öffne **Berichte** und **Wähle einen Bericht**.
2. Wähle einen **Zeitraum**: 7 Tage, 30 Tage, ein Quartal oder eigene Daten.
3. Drücke **CSV exportieren** oder **XLSX exportieren**, um ihn herunterzuladen.

![Screenshot: die Seite „Berichte“ mit einem gewählten Bericht](screenshot:sm-reports)

Jede Person sieht nur die Berichte, die ihre Rolle erlaubt, eingegrenzt auf ihren Bereich.

## Einen Bericht planen

1. Drücke **Planen…**.
2. Wähle den Bericht, die Häufigkeit, das Format und wer ihn erhält. Drücke **Zeitplan erstellen**.
3. Nutze bei einem vorhandenen Zeitplan **Jetzt ausführen**, **Pausieren** oder **Fortsetzen**.

Empfangende müssen diesen Bericht ebenfalls öffnen dürfen.

## Eine Ansicht speichern

Öffne **Ansichten**, drücke **Aktuelle Ansicht speichern…**, benenne sie und drücke **Ansicht speichern**. Nutze **Mit dem Makerspace teilen**, um sie deinem Team zu geben.

## Das Audit-Protokoll

1. Öffne **Audit-Protokoll**. Es listet jede Änderung in deinem Space auf; nichts darin kann bearbeitet oder gelöscht werden.
2. Filtere nach Aktion, Person, geänderter Sache oder Datum.
3. Öffne einen Eintrag für seine Details.
4. Drücke **Diese Einträge prüfen**, um sicherzugehen, dass nichts manipuliert wurde.

## Web-Telemetrie

Öffne bei eingeschaltetem Analytics-Modul **Berichte → Analytics → Web-Telemetrie**. Wähle einen Anbieter für Seitenanalysen und gib seine öffentliche Website- oder Mess-ID ein; wähle `none`, um sie auszuschalten. Umami braucht seine Website-UUID und einen von deinem Betreiber genehmigten Endpunkt. Sitzungswiedergabe und Diagnose sind getrennte Optionen. Die Wiedergabe ist auf die anonyme öffentliche Seite `/about` beschränkt. Jede Erfassung setzt die Einwilligung der besuchenden Person voraus, und private oder unbekannte Seiten sind ausgeschlossen. Füge kein Server-Secret in diese öffentlichen Einstellungen ein. Bitte deinen Betreiber, Ziele zu genehmigen und die Datenschutzkontrollen zu prüfen, bevor du einen Anbieter aktivierst.

Firebase-Browserbenachrichtigungen nutzen eine eigene Einwilligung für Benachrichtigungen und eine eigene Einrichtung des Dienstkontos; das Aktivieren von Analytics aktiviert keine Hinweise. Dein Betreiber kann die Einrichtung und die Grenzen erklären.

> **Wer das tun kann:** Berichte richten sich nach dem Bereich jeder Person (Finanzen, Audit, Maschinen, Veranstaltungen, Buchungen). Das Audit-Protokoll braucht die Audit-Aktion, die die Space-Leitung und die Inventarverwaltung haben.
