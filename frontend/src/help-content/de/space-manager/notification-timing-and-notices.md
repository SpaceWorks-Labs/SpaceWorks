---
title: Benachrichtigungszeiten, Ruhezeiten und Mitteilungen
summary: Lege Ruhezeiten, die tägliche Zusammenfassung und Erinnerungen zu Geld-Mitteilungen fest und wisse, welche Mitteilungen immer durchkommen.
order: 72
keywords: Ruhezeiten, Zusammenfassung, tägliche Zusammenfassung, Zustellzeiten, Erinnerungen, Kostenerstattungs-Erinnerungen, Geld-Mitteilungen, Sicherheitsmitteilungen, Hosting-Rechnung, Fehlerhinweise, Kontingentwarnung, Mitteilungen anpassen, quiet hours, digest, daily digest, delivery times, reminders, reimbursement reminders, money notices, security notices, hosting invoice, failure alerts, quota warning, notice customisation
modules: notifications
---
Mitglieder und Teammitglieder wählen ihre Kanäle selbst (siehe [Benachrichtigungen, Chaträume und E-Mail](help:space-manager/notifications-and-channels)). Du legst die Standards deines Space dafür fest, **wann** optionale Mitteilungen zugestellt werden.

## Zustellzeiten festlegen

1. Öffne **Einstellungen**, dann **Benachrichtigungen** und dann **Zustellzeiten für Benachrichtigungen**.
2. Lege **Ruhig ab** und **Ruhig bis** fest. Die Zeiten richten sich nach der Zeitzone deines Space.
3. Lege **Tägliche Zusammenfassung um** fest und kreuze **Tägliche Zusammenfassungen standardmäßig an** an, wenn Mitglieder mit gebündelten optionalen E-Mails starten sollen. Jedes Mitglied kann das in den eigenen Einstellungen ändern.
4. Kreuze die Kanäle an, für die diese Zeitregeln gelten.
5. Gib optional ein **Signaturgeheimnis für eingehende Bounces** ein (mindestens 32 Zeichen), damit dein E-Mail-Anbieter Bounces melden kann. Lass das Feld leer, um das aktuelle beizubehalten.
6. Speichere über die Leiste, die erscheint, sobald du etwas änderst (oder verwirf).

![Screenshot: Notification delivery times](screenshot:sm-notification-timing)

Ruhezeiten und Zusammenfassungen schaltest du unter **Einstellungen**, **Funktionen** ein (**Ruhezeiten** und **Tägliche Benachrichtigungs-Zusammenfassungen**). Ruhezeiten verzögern optionale Push-, SMS- und WhatsApp-Nachrichten; der Posteingang erfasst trotzdem sofort alles. Sicherheitswarnungen und erforderliche Sicherheitsmitteilungen werden nie verzögert.

## Kostenerstattungs-Erinnerungen und Prüfwarteschlangen

Im selben Bereich lässt dich **Kostenerstattungs-Erinnerungen und Prüfwarteschlangen** bis zu vier Erinnerungszeiten wählen, von einer Stunde bis dreißig Tage, für die Vergabefrist, die Antragsfrist (beide vor der Frist) und die Zahlungsempfänger-Angaben (nachdem eine Auszahlung angelegt wurde). Bleibt die Auswahl leer, ist diese Erinnerung aus. Du kannst auch die Prüfwarteschlangen des Teams (eingereichte Anträge, Einsprüche, Zahlungsempfänger-Angaben zur Prüfung) in einer Zusammenfassung bündeln; dafür brauchst du die Zusammenfassungs-Funktion und eine reine E-Mail-Kanalauswahl, sonst erhält das Team sofortige Mitteilungen.

## Was Menschen anpassen können

Jede Person kann in den eigenen Einstellungen: Kanäle pro Kategorie wählen, E-Mail anfordern, wenn sonst nichts zustellen könnte, Ruhezeiten für eine Kategorie festlegen und einzelne Mitteilungen unter **Wähle Veranstaltungen in dieser Kategorie** an- oder abhaken. Erforderliche Mitteilungen sind mit **Erforderlich** gekennzeichnet und lassen sich nicht ausschalten. Siehe [Posteingang und Benachrichtigungen](help:member/inbox-and-notifications).

## Mitteilungen, die immer durchkommen

- **Erforderliche Sicherheitsmitteilungen** gehen an jeden Kanal, den die Person verifiziert hat, und ignorieren Ruhezeiten und optionale Auswahl: eine Anmeldung von einem neuen Gerät oder Passkey, eine Änderung von Passwort, Zwei-Faktor-Anmeldung oder Wiederherstellung, der Verlust einer Team-, Admin- oder Geldrolle sowie ein Konto, das eingeschränkt oder wiederhergestellt wird. Sie respektieren weiterhin eine Adresse, die hart zurückgewiesen oder rechtlich abbestellt wurde, und widerrufene Einwilligungen. Eine Rolle zu erhalten ist eine gewöhnliche Mitteilung, die standardmäßig an ist.
- **Geld-Mitteilungen** erreichen die Person, die Geld erhält oder schuldet: Forderungen, Erstattungen, Begleichungen, Kostenerstattungs-Zusagen und -Entscheidungen sowie Auszahlungsmeldungen. Sie sind standardmäßig an; Mitglieder können den Kanal wählen.

## Mitteilungen an die Space-Leitung

- **Integrationsfehler**: Beim ersten Fehler gehen sofort eine Posteingangs-Mitteilung und eine E-Mail an die Space-Leitung, danach höchstens eine pro Integration und Art je Abklingzeit. Ein Fehler, der 24 Stunden anhält, wird außerdem an den Plattformbetrieb eskaliert. Abklingzeit und Eskalationszeiten legt der Plattformbetrieb fest, nicht der einzelne Space.
- **Kontingentwarnungen** gehen per E-Mail an die Space-Leitung, wenn ein Benachrichtigungskontingent fast aufgebraucht ist.
- **Hosting-Rechnungen** (gehostete Spaces): Space-Leitung und alle Rechnungskontakte erhalten Mitteilungen, wenn eine Rechnung ausgestellt wird, bald fällig, überfällig oder bezahlt ist und wenn eine storniert wird.

## Erinnerungen zu Mitgliedschaft und Zahlung

Unter **Einstellungen**, **Benachrichtigungseinstellungen** legt der Erinnerungsbereich fest, wie Erinnerungen verschickt werden. Jede Erinnerung geht pro Mitglied einmal raus: über den bevorzugten Kanal, dann über deine **Ausweichreihenfolge** (WhatsApp, SMS, Telegram, Slack, Mattermost, Discord) und zuletzt per E-Mail. Der nächste Kanal wird nur versucht, wenn der erste fehlschlug oder abgelehnt wurde; Ruhezeiten verzögern eine Erinnerung, verwerfen sie aber nie, und ein Mitglied, das mit STOP antwortet, wird auf diesem Kanal übersprungen.

- Erinnerungsarten: Verlängerung fällig, Karenzzeit begonnen, Karenzzeit endet, abgelaufen, Zahlung ausstehend und Antrag wartet. „Karenzzeit endet“ ist standardmäßig an; „Zahlung ausstehend“ beginnt nach 48 Stunden und „Antrag wartet“ nach 3 Tagen (setze 0, um eines davon auszuschalten).
- **Formulierung**: Schreibe einen eigenen Text für eine Erinnerung mit den Platzhaltern `{first_name}`, `{space_name}`, `{plan}`, `{due_date}`, `{amount}` und `{link}`. Die Vorschau zeigt die E-Mail und die Textnachricht mit Zeichen- und SMS-Segmentzahl. **Standardtext verwenden** entfernt deinen Text. WhatsApp behält seine genehmigten Vorlagen.
> **Wer das tun kann:** die Space-Leitung. Teammitglieder sehen nur ihre eigenen Mitteilungseinstellungen.
