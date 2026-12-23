---
title: Zahlungen und Offline-Belege
summary: Verfolge jede Forderung, erfasse persönlich entgegengenommenes Geld mit Beleg und verschicke Zahlungslinks.
order: 10
keywords: Zahlungen, Forderungen, als bezahlt markieren, Bargeld, UPI, Überweisung, Beleg, Begleichung, erlassen, Zahlungslink, Beleg korrigieren, payments, charges, mark paid, cash, upi, bank transfer, receipt, settlement, waive, pay link, correct receipt
actions: manage_events
---
**Zahlungen** listet jede Forderung auf, die dein Space erhoben hat: was einzuziehen ist, was online oder persönlich bezahlt wurde und was erlassen oder storniert wurde.

## Persönlich entgegengenommenes Geld erfassen

1. Öffne **Zahlungen**. Filtere nach **Abzuholen**.
2. Drücke in einer Zeile auf **Als bezahlt markieren**. Für mehrere auf einmal wählst du sie aus und drückst **Als persönlich bezahlt markieren**.
3. Wähle unter **Zahlung erfassen** die Zahlungsart (Bargeld, UPI, Überweisung, Kartenterminal, Scheck, Sonstiges), trage eine Referenz und das Eingangsdatum ein.
4. Drücke **Beleg speichern**.

![Screenshot: the Record payment dialog](screenshot:fin-record-payment)

Du erfasst, was passiert ist; es wird kein Geld bewegt. Jeder Beleg bleibt erhalten, und einen Fehler korrigierst du mit **Beleg korrigieren**, das eine Korrektur hinzufügt, statt das Original zu ändern.

## Eine Forderung erlassen

**Erlassen** storniert eine Forderung, die nicht bezahlt werden soll. Dafür brauchst du die Berechtigung für den jeweiligen Bereich.

## Zahlungslinks

Wo Zahlungslinks aktiviert sind, drücke in einer Zeile auf **Zahlungslink**, gib optional eine E-Mail-Adresse an und drücke **Link erstellen**. Der Link bezahlt genau diese eine Forderung, auch für jemanden ohne Konto. Links gelten standardmäßig 14 Tage; ein neuer Link storniert den alten.

## Vier-Augen-Prüfung

Wo die Vier-Augen-Prüfung eingeschaltet ist, wartet ein erfasster Beleg unter **Finanzen**, **Offline-Zahlungen**, bis eine zweite Person mit der Zahlungsberechtigung auf **Bestätigen** (oder **Ablehnen**) drückt. Niemand bestätigt den eigenen Beleg.

## Einzugsliste

Wo die Einzugsliste eingeschaltet ist, erfasst **Finanzen**, **Einzugsliste** bis zu 200 Offline-Zahlungen auf einmal, zum Beispiel nach einem Treffen.

1. Tippe jede Forderungsnummer ein, oder kopiere Zeilen aus einer Tabelle und nutze **Aus einer Tabelle einfügen** (Spalten: Forderungsnummer, Zahlungsart, Referenz, Eingangsdatum).
2. Korrigiere jede rot markierte Zeile und drücke dann **Zahlungen erfassen**.

Jede Zeile wird für sich beglichen, mit eigenem Beleg: Eine Forderung, die bereits bezahlt oder nicht gefunden wurde, schlägt allein fehl, und der Rest wird trotzdem verbucht. Bei eingeschalteter Vier-Augen-Prüfung wartet jede Zeile wie üblich auf eine zweite Person.

## Bargeld in der Kasse

**Finanzen**, **Bargeld in der Kasse** zeigt für jede Person, die Bargeld angenommen hat, was sie erhalten hat, abzüglich der Bar-Erstattungen, die sie gezahlt hat, und des Bargelds, das sie abgegeben hat. Wenn jemand Bargeld an die Kasse oder die Bank weitergibt, drücke in der Zeile der Person auf **Übergabe erfassen**. Eine Übergabe ist im Hauptbuch eine Umbuchung, keine Ausgabe.

> **Wer das tun kann:** Team-Mitglieder, die Zahlungen erfassen, und die Verwaltungen der einzelnen Bereiche für ihre eigenen Forderungen; zum Ansehen ist die Finanzansicht nötig. Die Veranstaltungsleitung sieht nur Veranstaltungsforderungen.
