---
title: Den Shop einrichten
summary: Wähle Shop-Funktionen, Regeln und Zugriff und bereite dann Katalog und Bestand vor.
order: 10
keywords: Shop, Einrichtung, Shop-Leitung, Funktionen, Reservierungen, Rückgaben, Abholung, Regeln, Mitgliederpreise, Steuer, Einstellungssperren, shop, setup, shop manager, features, holds, returns, pickup, policy, member prices, tax, settings locks
modules: shop
---
Jeder Makerspace hat einen eigenen Shop nur zur Abholung für Sets, Verbrauchsmaterial und Merchandise.

## Den Shop öffnen

1. Die Space-Leitung öffnet **Einstellungen → Module** und schaltet **Shop** ein.
2. Die Space-Leitung aktiviert unter Funktionen **Forderungen erfassen** und **Shop-Verkäufe erfassen**. Ist die Erfassung der Shop-Verkäufe ausgeschaltet, können Käufer:innen stöbern, aber keine Bestellungen aufgeben, und die Kasse kann nichts verkaufen.
3. Gib der Person, die den Shop betreut, unter **Team & Rollen** die Rolle **Shop-Leitung**.
4. Öffne **Shop → Einstellungen**, um die unten genannten Shop-Funktionen und Regeln zu wählen. Füge unter **Katalog** Produkte hinzu und erfasse dann unter **Bestand** den Bestand.

![Screenshot: the shop features under Features](screenshot:shop-features)

## Shop-Funktionen

Jeder Schalter behält bestehende Datensätze, wenn er ausgeschaltet wird. Die Space-Leitung kann einen Schalter für die Shop-Leitung sperren; die Sperre und der Schreibschutz erscheinen neben ihm.

| Schalter | Was er aktiviert |
| --- | --- |
| Online-Shop | Neue Bestellungen von der öffentlichen Shop-Seite |
| Gast-Checkout | Käufer:innen ohne Konto, nach einem per E-Mail gesendeten Bestätigungscode |
| Bestandsreservierung beim Bezahlen | Bestand reservieren, solange eine Bestellung auf Zahlung wartet |
| Mitgliederpreise | Produkte nur für Mitglieder und passende Mitgliederrabatte |
| Steuerklassen des Shops | Ein Steuersatz und HSN-Code des Produkts; Preise enthalten die Steuer |
| Rückgaben und Erstattungen | Zurückgegebene Artikel erfassen und einen Erstattungsfall eröffnen |
| Kassenabschluss | Die Kassenschublade öffnen, zählen und schließen |
| Abholung bei Veranstaltungen | Käufer:innen eine passende Veranstaltung als Abholort wählen lassen |
| Limits pro Bestellung | Die Höchstmenge eines Produkts pro Bestellung |
| Bestand auf der Shop-Seite | Einem einzelnen Produkt erlauben, seinen genauen Bestand zu zeigen |
| Shop-Belege | Einen Bestellbeleg drucken oder per E-Mail senden |
| Nachbestellung bei geringem Bestand | Meldebestände der Varianten und Vorschläge bei geringem Bestand |
| Set-Bündel | Ein Set verkaufen, indem Bestand aus seinen Komponentenvarianten entnommen wird |
| Verbrauchsmaterial aus dem Inventar verkaufen | Eine Variante mit einem Verbrauchsmaterial im Inventar des Makerspace verknüpfen |

Wenn du **Verbrauchsmaterial aus dem Inventar verkaufen** ausschaltest, werden neue Verkäufe verknüpfter Varianten und davon abhängiger Bündel gestoppt. Bestehende bezahlte Bestellungen, Reservierungen, Rückgaben und gespeicherte Verknüpfungen bleiben unberührt. Ausleihbare Werkzeuge können über diese Verknüpfung nicht verkauft werden.

## Regeln für Reservierungen, Rückgaben und Abholung

| Einstellung | Standard | Erlaubter Wert |
| --- | --- | --- |
| Online-Reservierung | 15 Minuten | 5–120 Minuten |
| Reservierung bei Zahlung am Empfang | 48 Stunden | 1–720 Stunden |
| Rückgabefrist | 14 Tage nach der Zahlung | 0–365 Tage; null bedeutet keine Rückgaben |
| Erste Abholerinnerung | 3 Tage nach Bereitstellung | 1–90 Tage |
| Zweite Abholerinnerung | 7 Tage nach Bereitstellung | 1–180 Tage, nach der ersten Erinnerung |
| Nicht abgeholte stornieren nach | 30 Tage | 1–365 Tage |
| Abholhinweis | Leer | Bis zu 300 Zeichen: wo und wann Käufer:innen abholen |
| Shop-Regeln | Leer | Bis zu 2.000 Zeichen, vor dem Bestellen und Bezahlen angezeigt |

**Einstellungen speichern** speichert nur die bearbeitbaren Werte, die du geändert hast. Ein gesperrter Wert bleibt für die Shop-Leitung schreibgeschützt; die Space-Leitung kann ihn ändern und die Sperre aufheben. Das Backend prüft diese Berechtigungen vor dem Speichern noch einmal.

## Preise, Rabatte und Zahlungen

Lege den normalen Preis jeder Variante im **Katalog** fest. Mitgliederrabatte verwaltet die Space-Leitung unter **Einstellungen → Preisgestaltung → Mitgliederrabatte**; wähle **Shop** als Bereich für einen Rabatt nur für den Shop. Der Shop verwendet seine Variantenpreise und hat keinen eigenen Reiter für Preislisten.

Online-Zahlung braucht zusätzlich das Modul Zahlungen, konfigurierte Zugangsdaten für den Zahlungsanbieter und die Berechtigung für Online-Zahlung im Shop. Diese Finanzeinstellungen gehören der Space-Leitung. Ohne Online-Zahlungsanbieter erfasst das Hauptbuch trotzdem, was geschuldet wird, und das Team kann die Zahlung am Empfang annehmen.

Siehe [Produkte, Preise und Bestand](help:shop-manager/products-and-stock), [Verkauf am Empfang](help:shop-manager/front-desk-sales) und [Bestellungen, Abholungen und Rückgaben](help:shop-manager/orders-and-returns).

> **Wer das tun kann:** Die Space-Leitung installiert den Shop, aktiviert die Erfassung von Verkäufen, verwaltet die Finanzeinstellungen und vergibt Rollen. Eine Shop-Leitung steuert die eigenen Einstellungen und Funktionen des Shops, sofern die Space-Leitung sie nicht sperrt.
