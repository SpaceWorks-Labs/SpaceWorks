---
title: Die Auftragswarteschlange führen
summary: Nimm Auftragsanfragen von Mitgliedern an, sende Angebote, führe Aufträge einzeln oder als Stapel aus und schließe sie ab oder markiere sie als fehlgeschlagen.
order: 20
keywords: Auftragsanfragen, Warteschlange, Angebot, Auftrag annehmen, Auftrag starten, Stapel, abschließen, fehlgeschlagen, Abholung, 3D-Druck, Service-Warteschlange, job requests, queue, quote, accept job, start job, batch, complete, failed, pickup, 3d printing, service queue
modules: machine_service
---
## Wähle, wie ein Typ Aufträge annimmt

1. Öffne den Maschinentyp, dann **Einstellungen**, dann **Auftragsanfragen**.
2. Hake **Mitglieder können Auftragsanfragen für diesen Typ senden** an.
3. Wähle, wann ein Angebot nötig ist: wenn der Auftrag einen Preis hat, immer, ab einem Betrag oder nie.
4. Wähle, wann Mitglieder zahlen: wenn der Auftrag erledigt ist oder bevor er in die Warteschlange kommt.
5. Lege die offenen Aufträge pro Mitglied und die längste Auftragsdauer fest und drücke **Auftragseinstellungen speichern**.

## Die Warteschlange abarbeiten

1. Öffne **Service-Warteschlange** beim Typ.
2. Für jede Anfrage: **Auftrag annehmen**, **Angebot senden**, **Um Änderungen bitten** oder **Auftrag ablehnen**.
3. **Einer Maschine zuweisen** und **Auftrag starten**. **Als dringend markieren** schiebt ihn nach vorn.
4. Wenn er fertig ist, drücke **Auftrag abschließen**, mit den tatsächlichen Minuten und dem Abholort. Wenn etwas schiefging, nutze **Auftrag als fehlgeschlagen markieren** und gib an, was passiert ist und wessen Schuld es war.

![Screenshot: die Service-Warteschlange mit Auftragsaktionen](screenshot:mm-service-queue)

Wenn ein Lauf durch Verschulden des Space oder der Maschine fehlschlägt, zahlt das Mitglied nichts, und der Auftrag kommt wieder an den Anfang der Warteschlange.

## Stapel

Wo der Stapelstart aktiv ist, öffne das **Warteschlangen-Board**, hake zwei oder mehr Aufträge an und drücke **Als Stapel starten**, dann **Stapel starten**. Beende mit **Charge abschließen**.

## Drucken

3D-Druck ist ein Maschinentyp wie jeder andere. **Nutzung erfassen** hält Filament und Minuten fest, die außerhalb eines Auftrags verbraucht wurden.

> **Wer das tun kann:** Maschinenverwaltung für ihre Typen und die Space-Leitung. Fertige Aufträge werden bei den [Auftragsabholungen](help:handover/job-handover) übergeben.
