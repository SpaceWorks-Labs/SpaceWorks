---
title: Verschlüsselungsschlüssel und zeilenbasierte Sicherheit
summary: Rotiere die Verschlüsselung eines Space oder verschlüssele sie im Notfall neu, und prüfe, dass die Datenbank Spaces voneinander getrennt hält.
order: 50
keywords: Verschlüsselungsschlüssel, rotieren, neu verschlüsseln, Notfall, Suchschlüssel, Browserschlüssel, zeilenbasierte Sicherheit, RLS, nur berichten, erzwungen, Datenbankrolle, encryption keys, rotate, re-key, emergency, search key, browser key, row-level security, rls, report-only, enforced, database role
---
## Die Verschlüsselungsschlüssel eines Space

1. Öffne in der Plattform-Konsole **Spaces**. Öffne auf der Karte des Space **Verwalten** und wähle **Schlüssel**.
2. Lies die Versionen des aktiven Datenschlüssels und des Suchschlüssels ab.
3. **Den Datenschlüssel erneuern**: Neue Daten verwenden sofort einen neuen Schlüssel, und ältere Datensätze werden im Hintergrund neu verschlüsselt.
4. **Notfall-Neuverschlüsselung** tut dasselbe und benachrichtigt die Leitungen des Space beim Start und beim Abschluss.
5. **Den Suchschlüssel erneuern** indiziert den Space neu. **Den Browser-Schlüssel erneuern** ersetzt den öffentlichen Website-Schlüssel; der alte funktioniert noch 72 Stunden lang weiter.
6. Gib den Namen in der Webadresse des Space ein, bestätige deine Identität und beobachte dann die Liste der Schlüsselaufträge.

![Screenshot: die Schlüssel eines Space](screenshot:op-space-keys)

Pro Space läuft jeweils ein Auftrag, jede Aktion wird im Space protokolliert, und Sicherungen bleiben wiederherstellbar.

## Zeilenbasierte Sicherheit

Die Datenbank selbst kann Spaces voneinander getrennt halten, als Absicherung hinter den eigenen Prüfungen der App.

1. Öffne wie oben **Schlüssel** eines beliebigen Space. Ein Hinweis ganz oben nennt den Modus, wenn der Schutz nicht ganz an ist: nur berichten, inaktiv oder aus. Kein Hinweis heißt, dass die Regeln erzwungen werden. `/control/` zeigt die Einzelheiten unter **Zeilenbasierte Sicherheit**, wenn du es [eingeschaltet hast](help:host-operator/control-plane-access).
2. **Nur berichten** bedeutet, dass die App als Datenbank-Eigentümerin verbunden ist: Wechsle zur engeren mitgelieferten App-Rolle, um die Regeln zu erzwingen.
3. **Inaktiv** bedeutet, dass die Rolle die Regeln umgeht (ein Superuser oder eine Rolle, der das erlaubt ist).
4. Fehlen bei Tabellen die Regeln, synchronisiere sie (Migrationen tun das ebenfalls) und prüfe erneut im strikten Modus.

Die App startet immer, egal welcher Modus gilt; „Nur berichten“ protokolliert Lesezugriffe über Spaces hinweg, ohne sie zu stoppen. Setze die Probe-Rolle nie auf einem Produktionsserver.

> **Wer das tun kann:** die Host-Betreiber:innen, angemeldet als Plattform-Superadmin.
