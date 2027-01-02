---
title: Artikel im Stapel importieren
summary: Hole eine ganze Inventarliste in einem Rutsch aus einer Tabelle herein.
order: 80
keywords: Stapelimport, Tabelle, Artikel hochladen, Tabelle einfügen, QR-Code, vorhandene Etiketten, bulk import, csv, xlsx, excel, spreadsheet, upload items, paste table, qr code, existing labels
modules: bulk_import
---
1. Öffne **Stapelimport**.
2. Lade eine CSV- oder Excel-Datei hoch, füge eine Tabelle ein oder nutze JSON.
3. Sage unter **Spalten zuordnen** Space Works, welche Spalte was enthält. Setze jede Spalte, die du nicht brauchst, auf **Nicht importieren**.
4. Drücke **Prüfen** und kontrolliere die Zeilen.
5. Drücke **Import**. Sobald **Import abgeschlossen** erscheint, drücke **Inventar anzeigen →**.

![Screenshot: der Schritt „Spalten zuordnen“ eines Stapelimports](screenshot:im-bulk-import)

**Hast du schon QR-Etiketten?** Füge eine Spalte **qr_code** mit dem Wert hinzu, den das Etikett des jeweiligen Artikels codiert. Die Etiketten funktionieren, sobald der Import fertig ist. Die Prüfung markiert einen Code, der in deiner Datei doppelt vorkommt, bereits mit einem anderen Artikel verknüpft ist oder widerrufen wurde, und **Import** bleibt gesperrt, bis du das behoben hast. Codes gehören an Artikel, die nach Menge geführt werden; Etiketten für einzelne Einheiten verknüpfst du im **Scanner**.

Wenn ein Import fehlschlägt, bringt dich **Prüfen und erneut versuchen** zurück, um die Datei zu korrigieren. Importierte Artikel starten mit den Mengen aus deiner Datei, und jeder wird im Audit-Protokoll festgehalten.

> **Wer das tun kann:** Inventarverwaltung und die Space-Leitung.
