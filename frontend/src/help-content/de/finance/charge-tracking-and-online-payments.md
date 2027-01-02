---
title: Offene Forderungen, Online-Zahlungen und Offline-Belege
summary: Warum eine Forderung auch ohne Zahlungsanbieter erfasst wird, was die Online-Zahlung einschaltet und wie eine Barzahlung beglichen wird.
order: 5
keywords: Webhook, Webhook-URL, Signaturgeheimnis, Forderungen erfassen, offene Forderungen, Online-Zahlungen, Zahlungsmodul, Stripe, Razorpay, nur Bargeld, nicht zugeordnet, Offline-Begleichung, Beleg, charge tracking, money owed, track money owed, online payments, payments module, stripe, razorpay, cash only, unclaimed, offline settlement, receipt, charges.enabled
actions: manage_events
---
Space Works trennt zwei Fragen, die leicht verwechselt werden: **Wird eine Schuld erfasst?** und **Kann sie online bezahlt werden?**

## Erfassen, was Leute schulden

Eine Forderung wird erfasst, wenn **Forderungen erfassen** eingeschaltet ist, plus der Schalter für die jeweilige Art von Geld. Du findest sie unter **Einstellungen**, **Funktionen**:

- **Forderungen erfassen** ist der Hauptschalter. Ausgeschaltet bedeutet: Der Space berechnet nichts.
- **Buchungsforderungen erfassen**, **Veranstaltungsforderungen erfassen**, **Maschinenforderungen erfassen**, **Mitgliedschaftsforderungen erfassen** und **Ausleihforderungen erfassen** schalten jeweils eine Art von Schuld. Ein Space mit kostenloser Ausleihe und kostenpflichtigen Maschinen kann nur den Schalter für Ausleihen ausschalten.
- Spenden und Sponsoren sowie der Shop haben eigene Schalter zur Erfassung.

Alle sind standardmäßig eingeschaltet. Keiner davon braucht einen Zahlungsanbieter: Ein Space, der nur Bargeld nimmt, hat trotzdem für jede kostenpflichtige Buchung, jeden Veranstaltungsplatz, jeden Maschinenauftrag, jeden Mitgliedsbeitrag, jede Kaution und jede Säumnisgebühr eine offene Forderung. So gibt es immer etwas, das du einziehen, begleichen und auswerten kannst.

## Online bezahlen lassen

Online-Zahlung ist ein zusätzlicher Weg obendrauf und muss bewusst aktiviert werden. Eine Forderung kann nur dann online bezahlt werden, wenn alles Folgende zutrifft:

1. Das Modul **Zahlungen** ist installiert.
2. Die Funktion **Zahlungen** (der Hauptschalter) ist eingeschaltet, ebenso der Schalter für die jeweilige Art von Geld.
3. Ein Zahlungskonto ist eingerichtet, entweder dein eigenes oder das der Plattform.

Fehlt etwas davon, sieht das Mitglied bei der Forderung **Im Space bezahlen** statt **Jetzt bezahlen**. Nichts geht verloren: Die Schuld steht weiterhin auf dem Reiter **Zahlungen** des Mitglieds. Eine Forderung, die entstand, bevor es einen Anbieter gab, bleibt nicht zugeordnet und wird dem Zahlungskonto zugeordnet, das der erste Online-Checkout tatsächlich nutzt.

![Screenshot: Settings, Features, with the Track money owed switches](screenshot:fin-charge-tracking)

## Space Works erfährt, dass eine Zahlung angekommen ist

Der Anbieter meldet jede Zahlung an eine Adresse deines Space, den Webhook. Ohne ihn kann eine Forderung offen bleiben, obwohl das Mitglied bezahlt hat.

1. Öffne **Einstellungen**, dann **Zahlungen & Abrechnung**, und wähle den **Zahlungsanbieter**.
2. Kopiere die **Webhook-URL** unter den Schlüsseln.
3. Lege im Dashboard des Anbieters einen Webhook mit dieser Adresse an und wähle die unten genannten Ereignisse.
4. Kopiere das Signaturgeheimnis, das der Anbieter für den Webhook anzeigt, füge es in Space Works in das Feld für das Webhook-Geheimnis ein und speichere. Bei Razorpay denkst du dir dieses Geheimnis selbst aus und trägst auf beiden Seiten dasselbe ein.

### Stripe-Ereignisse

`checkout.session.completed`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`, `checkout.session.expired`, `payment_intent.succeeded`, `payment_intent.payment_failed`, `charge.succeeded`, `charge.refunded`, `charge.refund.updated`, `refund.created`, `refund.updated`, `refund.failed`, `charge.dispute.created`, `charge.dispute.updated`, `charge.dispute.closed`, `charge.dispute.funds_withdrawn`, `charge.dispute.funds_reinstated`

Lass die beiden `async_payment`-Ereignisse nicht weg: Bankeinzüge werden nur durch sie gemeldet.

### Razorpay-Ereignisse

`payment_link.paid`, `order.paid`, `payment.captured`, `payment.failed`, `refund.created`, `refund.processed`, `refund.failed`, `payment.dispute.created`, `payment.dispute.under_review`, `payment.dispute.action_required`, `payment.dispute.won`, `payment.dispute.lost`, `payment.dispute.closed`

## Eine Forderung begleichen, die du selbst eingezogen hast

1. Öffne **Zahlungen** und filtere nach **Abzuholen**.
2. Drücke in der Zeile auf **Als bezahlt markieren**.
3. Wähle die Zahlungsart, trage die Referenz und das Eingangsdatum ein und drücke dann **Beleg speichern**.

Wenn du eine Forderung als bezahlt markierst, wird immer ein Beleg mit Zahlungsart, Referenz und Eingangsdatum erstellt. Belege werden nie bearbeitet oder gelöscht: Einen Fehler korrigierst du mit **Beleg korrigieren**, das eine Korrektur hinzufügt. Mehr zu Zahlungslinks, der Vier-Augen-Prüfung, der Einzugsliste und Bargeld in der Kasse findest du unter [Zahlungen und Offline-Belege](help:finance/payments-and-settlements).

## Was das Ausschalten bewirkt

Wenn du **Zahlungen** ausschaltest, starten keine neuen Online-Checkouts mehr; gespeicherte Zugangsdaten und alle bestehenden Forderungen bleiben unberührt. Eine Zahlung, die ein Anbieter bereits angenommen hat, wird trotzdem erfasst, sobald seine Bestätigung eintrifft. Das Hauptbuch selbst, das Forderungen, Belege, den Verlauf der Mitglieder und Berichte enthält, ist immer vorhanden.

> **Wer das tun kann:** Die Space-Leitung wählt die Schalter. Team-Mitglieder, die Zahlungen erfassen, und die Verwaltungen der einzelnen Bereiche begleichen die Forderungen für ihren Bereich.
