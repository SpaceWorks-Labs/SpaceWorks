---
title: Verschlüsselungsschlüssel und zeilenbasierte Sicherheit
summary: Rotiere die Verschlüsselung eines Space oder verschlüssele sie im Notfall neu, und prüfe, dass die Datenbank Spaces voneinander getrennt hält.
order: 50
keywords: Verschlüsselungsschlüssel, rotieren, neu verschlüsseln, Notfall, Suchschlüssel, Browserschlüssel, zeilenbasierte Sicherheit, RLS, nur berichten, erzwungen, Datenbankrolle, encryption keys, rotate, re-key, emergency, search key, browser key, row-level security, rls, report-only, enforced, database role
---
## Die Verschlüsselungsschlüssel eines Space

1. Öffne in `/control/` den Space und folge **Rotieren oder neu verschlüsseln**. Die Seite heißt **Verschlüsselungsschlüssel**.
2. Lies die Versionen des aktiven Datenschlüssels und des Suchschlüssels ab.
3. **Schlüssel rotieren**: Neue Daten verwenden sofort einen neuen Schlüssel, und ältere Datensätze werden im Hintergrund neu verschlüsselt.
4. **Notfall-Neuverschlüsselung** tut dasselbe und benachrichtigt die Leitungen des Space beim Start und beim Abschluss.
5. **Den Suchschlüssel erneuern** indiziert den Space neu. **Neuen Browserschlüssel ausstellen** ersetzt den öffentlichen Website-Schlüssel; der alte funktioniert noch 72 Stunden lang weiter.
6. Bestätige deine Identität und beobachte dann **Letzte Schlüsselaufträge**.

![Screenshot: die Seite „Verschlüsselungsschlüssel“](screenshot:op-space-keys)

Pro Space läuft jeweils ein Auftrag, jede Aktion wird im Space protokolliert, und Sicherungen bleiben wiederherstellbar.

## Zeilenbasierte Sicherheit

Die Datenbank selbst kann Spaces voneinander getrennt halten, als Absicherung hinter den eigenen Prüfungen der App.

1. Öffne in `/control/` **Zeilenbasierte Sicherheit** und lies den Modus ab: **Erzwungen**, **Nur berichten**, **Inaktiv** oder **Aus**.
2. **Nur berichten** bedeutet, dass die App als Datenbank-Eigentümerin verbunden ist: Wechsle zur engeren mitgelieferten App-Rolle, um die Regeln zu erzwingen.
3. **Inaktiv** bedeutet, dass die Rolle die Regeln umgeht (ein Superuser oder eine Rolle, der das erlaubt ist).
4. Fehlen bei Tabellen die Regeln, synchronisiere sie (Migrationen tun das ebenfalls) und prüfe erneut im strikten Modus.

Die App startet immer, egal welcher Modus gilt; „Nur berichten“ protokolliert Lesezugriffe über Spaces hinweg, ohne sie zu stoppen. Setze die Probe-Rolle nie auf einem Produktionsserver.

> **Wer das tun kann:** die Host-Betreiber:innen, angemeldet als Plattform-Superadmin.
