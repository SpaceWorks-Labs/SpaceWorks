---
title: QR-Etiketten und der Scanner
summary: Drucke QR-Etiketten im Stapel, drucke ein verlorenes neu, scanne, um alles zu finden, und widerrufe ein Etikett.
order: 50
keywords: QR, Etiketten, drucken, Stapel, neu drucken, Scanner, scannen, widerrufen, Aufkleber, Inventarstück, extern, vorhandene Etiketten, migrieren, qr, labels, print, batch, reprint, scanner, scan, revoke, sticker, asset, external, existing labels, migrate
---
## Etiketten drucken

1. Öffne **QR-Werkzeuge** (die Seite heißt **QR-Etiketten**) und drücke **Neuer Stapel**.
2. Gib einen Titel an und drücke **Stapel erstellen**.
3. Wähle unter **Etiketten hinzufügen** den **Etikettentyp** (**Artikel**, **Einheiten**, **Einheiten hinzufügen**, **Einheit neu drucken** oder **Behälter**), tippe, um den Artikel oder Behälter zu finden, und füge ihn hinzu. Bei Einheiten legst du außerdem die Anzahl und ein Etikett-Präfix fest.
4. Drücke **Alle herunterladen (ZIP)** und drucke.

Um viele Artikel auf einmal zu beschriften, wähle sie im **Inventar** aus und drücke in der eingeblendeten Leiste **Zu Etikettenstapel hinzufügen**. Das Etikett eines Behälters kannst du auch auf seiner Seite anzeigen und drucken: **Etikett anzeigen**, dann **Etikett drucken**.

![Screenshot: ein QR-Druckstapel mit hinzugefügten Etiketten](screenshot:im-qr-batch)

**Einen Bereich neu drucken** druckt ein neues Etikett für eine Einheit, die bereits existiert.

## Scannen

1. Öffne **Scanner** und scanne ein beliebiges Etikett.
2. Du siehst die Box, den Artikel oder die Einheit, zu der es gehört. **Inhalt anzeigen** listet auf, was in einer Box ist.
3. Wenn ein Etikett verloren oder kopiert wurde, drücke **QR-Code widerrufen** und bestätige. Drucke ein Ersatzetikett.

Ein widerrufenes Etikett funktioniert überall gleichzeitig nicht mehr.

Bei einer Box geht es genauso: Öffne **Behälter**, wähle die Box und drücke **Neuen Code vergeben**, dann drucke ihr neues Etikett. Das alte Etikett bleibt widerrufen und sagt das auch, wenn es jemand scannt.

## Vorhandene Etiketten nutzen

Wenn deine Werkzeuge schon eindeutige QR-Etiketten aus einem anderen System tragen, musst du sie nicht neu drucken.

1. Öffne **Scanner** und scanne das Etikett. Space Works sagt dir, dass der Code noch mit nichts verknüpft ist.
2. Drücke **Neuen Artikel erstellen**, um den Artikel jetzt anzulegen (der Code wird beim Speichern verknüpft), oder **Mit bestehendem Artikel verknüpfen**, wähle den Artikel oder die Einheit und drücke **Link bestätigen**.

Ein bereits verknüpfter Code zeigt den Artikel, zu dem er gehört, und behält diese Verknüpfung. Ein widerrufener Code kann nicht erneut verknüpft werden. Um viele Etiketten auf einmal zu verknüpfen, füge einem Stapelimport eine Spalte **qr_code** hinzu.

> **Wer das tun kann:** Teammitglieder mit der QR-Aktion (Inventarverwaltung, Space-Leitung).
