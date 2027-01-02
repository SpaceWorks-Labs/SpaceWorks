---
title: Mitglieder aus einer Datei oder einem Google Sheet importieren
summary: Bringe eine vorhandene Mitgliederliste in Space Works; alle werden eingeladen und treten bei, sobald sie annehmen.
order: 85
keywords: Import, CSV, XLSX, Excel, Google Sheets, Tabelle, Mitgliederliste, Migration, Sammeleinladung, import, csv, xlsx, excel, google sheets, spreadsheet, members list, migrate, bulk invite
features: membership.import
actions: manage_members
---
## Aus einer Datei

1. Öffne **Mitglieder**, dann **Import**, und drücke **Mitglieder importieren**.
2. Wähle eine CSV-, TSV- oder Excel-Datei (bis zu 5 MB und 5.000 Zeilen).
3. Sage Space Works unter **Ordne deine Spalten zu**, welche Spalte was enthält.
4. Drücke **Vorschau**. Jede Zeile zeigt, was passieren wird, etwa eine in der Datei wiederholte E-Mail. Eine bereits abgelaufene Laufzeit bleibt als Verlauf erhalten: Die Person tritt als abgelaufen bei, ohne Verlängerung und ohne Forderung.
5. Drücke **Import**, dann **Ergebnis als CSV herunterladen** für deine Unterlagen.

![Screenshot: die Importvorschau mit den Ergebnissen je Zeile](screenshot:sm-member-import)

## Aus einem Google Sheet

Wenn der Space es eingeschaltet hat:

1. Drücke in Google Sheets auf **Teilen** und setze **Allgemeiner Zugriff** auf **Jeder, der den Link hat · Betrachter**.
2. Wähle in **Mitglieder importieren** unter **Importieren aus** die Option **Google-Sheets-Link**.
3. Füge den Link bei **Tabellenlink** ein und drücke **Vorschau**.
4. Prüfe die Spalten und die Vorschau und drücke dann **Import**.

Es funktionieren nur per Link geteilte Tabellen; Space Works meldet sich nie bei Google an. Es liest das erste Tabellenblatt (oder das Blatt aus deinem Link), mit den Spaltennamen in Zeile 1, und speichert nichts. Wenn sich die Tabelle nach der Vorschau ändert, erstelle die Vorschau erneut.

## Was danach passiert

Jede Person erhält eine Einladung per E-Mail und wird Mitglied, sobald sie annimmt. Niemand wird in ihrem Namen mit einem bestehenden Konto verknüpft. In einem Space ohne Konten werden Zeilen nur als Datensätze gespeichert.

> **Wer das tun kann:** alle mit der Mitglieder-Aktion, sobald der Mitgliederimport eingeschaltet ist.
