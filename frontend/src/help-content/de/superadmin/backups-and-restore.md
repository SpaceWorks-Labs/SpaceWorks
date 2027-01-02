---
title: Plattformsicherungen und -wiederherstellungen
summary: Sichere einen Space oder die gesamte Plattform, lege den Zeitplan fest und stelle mit Vorschau wieder her.
order: 80
keywords: Sicherung, Wiederherstellung, Installationsarchiv, gesamte Plattform, Notfallwiederherstellung, zurückrollen, Zeitplan, Wiederherstellungspunkt, backup, restore, deployment archive, whole platform, disaster recovery, roll back, schedule, restore point
---
## Den Umfang wählen

Öffne **Sicherung & Wiederherstellung**. Wähle unter **Was gesichert oder wiederhergestellt werden soll** die **Gesamte Plattform** oder einen einzelnen Space.

## Ein Space

1. Klicke auf **Jetzt sichern** oder wähle einen Wiederherstellungspunkt.
2. Klicke auf **Wiederherstellen…**, prüfe die **Vorschau**, gib den Kurznamen des Space ein und bestätige mit deinem Passwort.
3. Beobachte den **Fortschritt der Wiederherstellung**.

Zuerst wird eine Sicherheitssicherung des Space erstellt.

Die Stationsgeräte (Kiosk, Check-in) des Space müssen nach einer Wiederherstellung neu eingerichtet werden: Gib jeder Station einen neuen Link und eine neue PIN. Die Vorschau sagt, wie viele es sind.

Die Vorschau und die abgeschlossene Wiederherstellung listen unter Umständen **Zahlungen, die ihren Bezug verlieren**. Diese Personen werden nicht automatisch benachrichtigt. Melde dich bei jeder und erstatte das Geld, wo nötig.

## Die gesamte Plattform

1. Klicke auf **Vollständiges Installationsarchiv erstellen**, um sofort zu sichern.
2. Lege die **Tägliche Vollsicherung** fest und wie lange Archive auf Abruf aufbewahrt werden.
3. Zum Wiederherstellen klickst du auf **Aus einem Backup wiederherstellen…**, wählst das Archiv und entscheidest dich für **Direkt zurückrollen** oder **Notfallwiederherstellung**.
4. Gib `deployment` ein und klicke auf **Wiederherstellung prüfen**. Lies den Bericht zu jeder Tabelle, bevor du fortfährst.

![Screenshot: Sicherung & Wiederherstellung mit dem Umfang „Gesamte Plattform“](screenshot:sa-backups)

Eine Wiederherstellung der gesamten Plattform ersetzt Live-Daten, und der letzte Schritt läuft auf dem Server. Siehe [Den Server sichern und wiederherstellen](help:host-operator/backups).

> **Wer das tun kann:** der Plattform-Superadmin; die Host-Betreiber:innen führen die Serverseite einer vollständigen Wiederherstellung aus.
