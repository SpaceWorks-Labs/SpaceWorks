---
title: Abzeichen für Veranstaltungen gestalten
summary: Gestalte das Abzeichen, das jeder Check-in-Schalter druckt, gib Crew und Referierenden ein eigenes Abzeichen und übertrage Designs zwischen Veranstaltungen.
order: 62
keywords: Abzeichen, Abzeichen-Designer, Namensschild, Lanyard, A6, CR80, Rollenabzeichen, Crew-Abzeichen, Vortragenden-Abzeichen, Wasserzeichen, Design importieren, Design exportieren, freie Zeichenfläche, badge, badge designer, name badge, lanyard, role badge, crew badge, speaker badge, watermark, import design, export design, free canvas
modules: events
features: events.badge_designer, events.role_badges
---
Der Abzeichen-Designer legt fest, was jeder Check-in-Schalter für diese Veranstaltung druckt. Er speichert laufend.

## Das Abzeichen gestalten

1. Öffne die Veranstaltung, dann **Ausweise und Tickets**, dann **Ausweisdesign**.
2. Wähle beim ersten Mal **Ausweis-Design starten**.
3. Wähle einen **Stil** (Classic, Bold oder Minimal), die **Farbe** und das **Papier**. Wähle **Ins Querformat drehen** (oder Hochformat), um das Papier zu drehen; wähle **Benutzerdefiniert** für jede Größe von 40 bis 300 mm.
4. Lege **Überschrift**, **Abzeichenbeschriftung** und **Fußzeile** fest. Gib in einem dieser Felder `{{team}}` ein, um das Team der teilnehmenden Person zu drucken.
5. Schalte unter **Logos** und **Auf dem Abzeichen anzeigen** Elemente ein oder aus. Füge unter **Anmeldeantworten** bis zu 8 Antworten hinzu und sortiere oder beschrifte sie um.
6. Klicke ein Element auf dem Abzeichen an, um es auszuwählen. Ziehe es oder nutze die Pfeiltasten (Umschalt verschiebt um fünf Rasterschritte). Lege rechts Größe, Fettdruck und Position fest; **Diesen Artikel zurücksetzen** setzt es zurück.
7. Füge optional ein Text-**Wasserzeichen** hinzu (Stärke, Farbe und Winkel). Bild-Wasserzeichen sind auf Abzeichen nicht verfügbar.
8. Wähle **Testausweis drucken**, um ein Muster in Originalgröße zu prüfen, und dann **Abzeichen veröffentlichen**. Die Schalter drucken die veröffentlichte Version.

![Screenshot: Der Abzeichen-Designer mit den Einstellungen, dem Abzeichen und dem ausgewählten Element](screenshot:em-badge-designer)

## Speichern und Offline-Arbeit

Änderungen werden einen Moment nach der Bearbeitung gespeichert. Der Status neben dem Titel lautet **Gespeichert**, **Ungespeicherte Änderungen**, **Speichern…**, **Nur auf diesem Gerät gespeichert** oder **Nicht gespeichert**. Ohne Verbindung bleibt das Design auf diesem Gerät und wird gespeichert, sobald du wieder online bist. Wenn du den Designer erneut öffnest und das Gerät ungespeicherte Änderungen behalten hat, wähle **Wiederherstellen** oder **Verwerfen**. Wenn jemand anderes zuerst gespeichert hat, wähle **Ihre Version laden** oder **Meine behalten**.

## Abzeichen für jede Rolle

Wenn Rollenabzeichen aktiviert sind, zeigen Tabs **Teilnehmende Person**, **Crew**, **Ehrenamtliche**, **Vortragende**, **Mentor:in**, **Jury** und **Veranstaltende**. Eine Rolle nutzt das Abzeichen der Teilnehmenden, bis du **Eigenes Design für …-Abzeichen** wählst. Dadurch entsteht eine Kopie des Abzeichens der Teilnehmenden mit der Beschriftung der Rolle.

## Ein Design zwischen Veranstaltungen übertragen

Wähle **Design exportieren**, um das Design als Datei zu speichern, und dann in einer anderen Veranstaltung **Design importieren**. Dateien aus SpaceWorks-Events lassen sich ebenfalls öffnen. Antworten, die das Formular der neuen Veranstaltung nicht hat, werden aufgelistet, mit einer Schaltfläche zum Entfernen.

## In eine freie Zeichenfläche umwandeln

**In freie Zeichenfläche umwandeln…** macht das Abzeichen zu einem gewöhnlichen Ausweisdesign, das du Ebene für Ebene bearbeitest. Das lässt sich nicht rückgängig machen; um zurückzukehren, starte ein neues Abzeichen-Design.

**Wer das tun kann:** alle, die die Veranstaltung bearbeiten können. Der Space schaltet den Designer mit `events.badge_designer` ein oder aus und Rollenabzeichen mit `events.role_badges` (beide standardmäßig an, beide setzen Veranstaltungsausweise voraus).
