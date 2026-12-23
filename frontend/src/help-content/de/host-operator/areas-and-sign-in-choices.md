---
title: Bereiche und Anmeldeoptionen wählen
summary: Die Bereichsfragen des Installers, die Auswahl von Zwei-Faktor-Anmeldung und Anbietern für Mitglieder und wie du sie später änderst.
order: 12
keywords: Installer, Bereiche, Einrichtungsbereiche, Inventar, Maschinen, Veranstaltungen, Buchungen, Mitgliedschaft, Online-Zahlungen, Berichte, Chat-Benachrichtigungen, MFA, GitHub, Google, Apple, set_login_methods, Ruhezeiten, Zeitzone, installer, areas, setup areas, inventory, machines, events, bookings, membership, online payments, reports, chat alerts, mfa, github, google, apple, set_login_methods, quiet hours, timezone
---
Der Installer fragt nach **Bereichen** statt nach einzelnen Modulen. Ein Bereich schaltet alle Module und unterstützten Funktionen darin ein, sodass du in den Worten antwortest, die deine Mitglieder verwenden.

## Die Bereiche

1. **Alle Bereiche aktivieren?** beantwortet alle auf einmal. Andernfalls wirst du nacheinander nach jedem einzelnen gefragt: **Inventar**, **Maschinen**, **Veranstaltungen**, **Buchungen**, **Mitgliedschaft**, **Online-Zahlungen**, **Berichte** und **Chat-Benachrichtigungen**.
2. Für jeden Bereich, den du einschaltest, stellt der Installer ein paar Folgefragen, zum Beispiel zu Ausleihlimits und Säumnisgebühren beim Inventar, zur Einweisungspflicht bei Maschinen, zur Standardzielgruppe für Anmeldungen bei Veranstaltungen, dazu, wie Leute beitreten (und optional einen ersten Tarif) bei der Mitgliedschaft, und zur Standardwährung.
3. Wähle, ob der Space als **Organisation** statt als Makerspace bezeichnet werden soll. Es ändert sich nur die Wortwahl.
4. Beantworte die Fragen, die immer gelten: die **Zeitzone**, die **Ruhezeiten** (Standard 22:00 bis 08:00) und ob **tägliche Zusammenfassungen** standardmäßig aktiv sind.

![Screenshot: die Bereichsfragen des Installers](screenshot:op-installer-areas)

Einiges ist immer aktiv, was auch immer du wählst: persönliche Konten (Registrierung und Mitgliederbereich), Benachrichtigungen und E-Mail, Erfassung von Geldbeträgen, Belegdokumente, Zahlungserinnerungen und Team-Einladungen. **Online-Zahlungen** fügt nur den Online-Checkout hinzu; offene Beträge zu führen und zu erfassen braucht den Bereich nicht. Siehe [Offene Beträge, Online-Zahlungen und Offline-Belege](help:finance/charge-tracking-and-online-payments). Die vorgeschlagenen Antworten richten sich nach der Art des Space: Ein Makerspace startet mit angehakten Bereichen Inventar, Maschinen und Berichte.

## Anmeldeoptionen

Vor den Bereichen fragt der Installer:

1. **Sollen Mitglieder auch die Zwei-Faktor-Anmeldung aktivieren können?** Das Team braucht immer die Zwei-Faktor-Anmeldung (eine Authenticator-App oder einen Passkey); diese Antwort gilt für Mitglieder und den Plattform-Superadmin.
2. **Welche Anmeldeoptionen gibt es neben E-Mail + Passwort?** Eine kommagetrennte Liste aus Google, Apple und GitHub, oder `none`. Standard ist Google.

Der Installer fragt nie nach Anbieterschlüsseln. Trage sie nach der Installation unter **Plattformeinstellungen**, **Anmeldeanbieter** ein; siehe [Plattformeinstellungen, Anmeldeanbieter und Hosting-Anfragen](help:superadmin/platform-settings).

## Später ändern

- **Bereiche**: Öffne als Space-Leitung **Einstellungen**, **Module** und **Funktionen** (siehe [Module und Funktionen auswählen](help:space-manager/modules-and-features)) oder nutze das Änderungsmenü des Installers.
- **Zwei-Faktor-Anmeldung und Anbieter**: Sie sind in `/control/` schreibgeschützt. Führe auf dem Server `manage.py set_login_methods --mfa on` (oder `off`) und `--providers google,apple,github,clerk` aus (leer oder `none` für keine Anbieter). Eine Änderung, durch die ein Konto keinen Zugang mehr hätte, wird abgelehnt. Erneute Läufe des Installers behalten deine späteren Entscheidungen.

## Anmeldung über Supabase und Firebase

Ein Supabase- oder Firebase-Projekt kann als Anmeldeanbieter für Mitglieder hinzugefügt werden, in der `/control/`-Konsole oder mit `manage.py add_identity_provider`. Der Server prüft das signierte Token des Projekts (und weist schwache oder veraltete zurück), bevor er die Person anmeldet; das Team schließt weiterhin den gewohnten zweiten Faktor ab.
> **Wer das tun kann:** die Host-Betreiber:innen mit Administratorzugriff auf den Server.
