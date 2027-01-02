---
title: Produkte, Preise und Bestand
summary: Konfiguriere Produkte, Variantenpreise und Fotos und erfasse dann den Bestand über das Bestandsbuch.
order: 20
keywords: Produkte, Katalog, Varianten, Optionen, Größe, Farbe, SKU, Barcode, Preis, Rabatt, Foto, Bestand, Nachbestellung, Bündel, Verbrauchsmaterial, products, catalogue, variants, options, size, colour, SKU, barcode, price, discount, photo, stock, reorder, bundle, consumable
modules: shop
---
## Ein Produkt hinzufügen oder bearbeiten

1. Öffne **Shop → Katalog → Neues Produkt**. Gib Name, Art, Kategorie, Einheit und Beschreibung ein.
2. Wähle **Auf der öffentlichen Shop-Seite anzeigen** und **Im Verkauf** wie passend. Ein Produkt nur für den Empfang bleibt beim öffentlichen Stöbern verborgen.
3. Füge für jede verkaufbare Größe oder Farbe eine Variante hinzu. Jede hat einen eigenen Namen, SKU oder Barcode, Preis, Aktivstatus und bis zu drei Paare aus Optionsname und -wert.
4. Nutze **Anzeigereihenfolge der Produkte** und die Anzeigereihenfolge der Variante, um sie anzuordnen; niedrigere Zahlen erscheinen zuerst. Bestehende Positionen bleiben unverändert, wenn du andere Angaben bearbeitest.
5. Konfiguriere, wo aktiviert, **Nur für Mitglieder**, das Maximum pro Bestellung, den genauen öffentlichen Bestand, Steuersatz und HSN-Code sowie den Meldebestand der Variante.
6. Speichere das Produkt. Öffne das gespeicherte Produkt erneut, um sein **Produktfoto** hinzuzufügen, zu ersetzen oder zu entfernen. Varianten teilen sich dieses Foto.

![Screenshot: a shop product with its variants](screenshot:shop-product)

Eine Kategorie ist das Etikett, mit dem Käufer:innen den Shop filtern; sie braucht keinen eigenen Bildschirm zum Anlegen. SKUs müssen innerhalb dieses Shops eindeutig sein. Das Archivieren von Produkten und Varianten nimmt sie aus dem Verkauf, behält aber ihre alten Bestellungen und den Bestandsverlauf.

## Preise und Mitgliederrabatte

Gib den normalen Preis jeder Variante ein. Wo Steuerklassen aktiviert sind, enthalten die Preise die Steuer; das Produkt kann seinen Satz und einen vier- bis achtstelligen HSN-Code angeben.

Es gibt kein zweites Feld für einen Mitgliederpreis bei jeder Variante. Die Space-Leitung legt passende Mitgliederrabatte unter **Einstellungen → Preisgestaltung → Mitgliederrabatte** an und kann eine Regel auf **Shop** und **Artikelpreis** eingrenzen. Wenn du **Mitgliederpreise** einschaltest, wird auch die Option **Nur für Mitglieder** eines Produkts aktiviert.

Der Server berechnet einen geänderten Warenkorb neu, bevor er aufgegeben wird. Sobald eine Bestellung aufgegeben ist, halten ihr Angebot und die Belegabbilder fest, was verkauft wurde; das Ändern des heutigen Produktpreises schreibt alte Bestellungen nicht um.

## Bestand erfassen

Öffne **Shop → Bestand**. Jede Variante zeigt ihre vorhandene, reservierte und verfügbare Menge.

- **Auffüllen** fügt hinzu, was angekommen ist.
- **Anpassen → Regalzählung** erfasst die gezählte Gesamtmenge als Änderung gegenüber dem aktuellen Stand.
- **Beschädigt** und **Im Space verbraucht** entnehmen Bestand und verlangen einen Grund.
- **Verlauf** zeigt die erfassten Bewegungen.

Der Bestand kann nicht unter null oder unter die aktiven Reservierungen sinken. Ein verknüpftes Verbrauchsmaterial aus dem Inventar nutzt die eigene Zählung des Inventars; bearbeite dafür nie eine zweite, unabhängige Zählung. Ein Set im Bündelmodus entnimmt Bestand aus den gewählten Komponentenvarianten.

Öffentliche Seiten zeigen **Auf Lager**, **Niedrig** oder **Ausverkauft**. Genaue Mengen erfordern sowohl **Bestand auf der Shop-Seite** als auch die eigene Option des Produkts für genaue Mengen. Interne Standorte, Verknüpfungen zu Inventarartikeln und andere Käufer:innen sind nicht öffentlich.

> **Wer das tun kann:** Die Shop-Leitung und die Space-Leitung verwalten Produkte und Bestand. Team-Mitglieder mit Shop-Ansicht können den Bestandsverlauf lesen. Regeln für Mitgliederrabatte und Finanzvorgaben bleiben Sache der Space-Leitung.
