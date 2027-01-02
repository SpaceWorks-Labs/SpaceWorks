---
title: Plattformeinstellungen, Anmeldeanbieter und Hosting-Anfragen
summary: Richte Plattform-E-Mail, Social-Anmeldung und Stripe Connect ein und bearbeite Anfragen von Spaces, die gehostet werden wollen.
order: 100
keywords: Plattformeinstellungen, E-Mail, SMTP, Google, Apple, GitHub, Anmeldeanbieter, Stripe Connect, Hosting-Anfragen, Anmeldemethoden, platform settings, email, smtp, google, apple, github, sign-in providers, stripe connect, hosting requests, login methods
---
## Wo die Plattformarbeit stattfindet

Die Plattformseiten öffnen sich, ohne dass du einen Space wählst. Nutze **Plattformkonsole öffnen** in der Space-Auswahl oder die Seitenleiste:

- **Plattform-Übersicht**, **Spaces** und **Plattform-Analysen**: Zustand, der Lebenszyklus jedes Space (erstellen, sperren, archivieren), Onboarding, Anfragen der Space-Leitungen und Ankündigungen.
- **Personen & Zugriff**: Suche jedes **Konto** heraus (deaktivieren, wieder aktivieren, Zwei-Faktor-Anmeldung zurücksetzen) sowie das **Team & Space-Leitungen** jedes Space. Nur du vergibst die Rolle Space-Leitung.
- **Plattformsicherheit**: **IP-Zugriff**-Regeln und automatische Sperren, die **Sicherheitssperren** jedes Space und das spaceübergreifende **Audit-Protokoll**.
- **Daten & Wiederherstellung**: **Sicherung & Wiederherstellung** für die gesamte Plattform oder einen Space, **Externe Kopien** in S3-kompatible Buckets, **Wiederherstellungsübungen** und **Umzüge auf Selbst-Hosting**.
- **Plattformeinstellungen**: die unten beschriebene Konfiguration.

## Plattformeinstellungen

Öffne die **Plattformeinstellungen**:

- **E-Mail**: die instanzweite Mail für Anmeldung, Passwort-Zurücksetzungen und Spaces, die keine eigene einrichten.
- **Anmeldeanbieter**: Anmeldung über Google, Apple und GitHub für Mitglieder (damit melden sich nur Mitglieder an, nie Team oder Superadmin). **Single Sign-on**: deine eigenen Identitätsanbieter, einschließlich **Clerk**.
- **Nachrichten & Apps**: Messaging-Anbieter und App-Konfiguration für die gesamte Bereitstellung.
- **Mobile Apps**: registrierte App-Identitäten und Bereitschaftsprüfungen. Lies den Hinweis jeder fehlgeschlagenen Prüfung, bevor du ihren Anbieter oder ihre App-Identität änderst.
- **Chat-Vorlagen**: Nachrichtenvorlagen der Plattform.
- **Stripe Connect** (gehostete Plattformen): deine Plattformschlüssel und Gebühr.
- **Version & Bereitstellung**: schreibgeschützte Fakten zu dieser Installation.

Gespeicherte Secrets bleiben verborgen; lass ein Feld leer, um den Wert zu behalten. Wird eine Zahlungszugangsdaten-Eintragung geleert, können verbundene Zahlungen aufhören zu funktionieren.

![Screenshot: Plattformeinstellungen mit dem Bereich E-Mail](screenshot:sa-platform-settings)

Trage unter **Anmeldeanbieter** die GitHub-Client-ID und das Client-Secret ein (das Secret wird verborgen gespeichert; **Gespeichertes GitHub-Secret leeren** entfernt es) und schalte dann mit **Anmeldemethoden** Passwort, Google/Apple/GitHub, Telefon, Selbstregistrierung und Passkeys ein oder aus. Eine Änderung, durch die jemand keinen Zugang mehr hätte, wird abgelehnt. Ob eine Methode genutzt werden kann, bestimmen weiterhin die Einstellungen der Bereitstellung und die konfigurierten Anbieter.

So bietest du **Clerk** an: Erstelle im Clerk-Dashboard eine OAuth-Anwendung (Scopes `openid`, `email`, `profile`), registriere die Adresse deiner Website als ihre Redirect-URI (zum Beispiel `https://members.example.org/`; Clerk vergleicht sie exakt) und kopiere die Client-ID und das Secret. Füge ihn dann unter **Single Sign-on → Neuer Anbieter → Clerk** mit deiner Clerk-Frontend-API-URL (zum Beispiel `https://clerk.example.com`), der Client-ID und dem Secret hinzu (verschlüsselt gespeichert, nie wieder angezeigt). Clerk ist aus, bis es bei der Installation gewählt oder mit `set_login_methods --providers clerk` eingeschaltet wird. Ein neuer Clerk-Anbieter startet mit **E-Mail-Autoverknüpfung aus**: Wer eine Clerk-E-Mail-Adresse hat, die zu einem bestehenden Konto passt, wird gebeten, sich anzumelden und explizit zu verknüpfen. Schalte die Autoverknüpfung nur ein, wenn die E-Mail-Bestätigung in deiner Clerk-Instanz verpflichtend ist; dann wird ein Mitglied mit bestätigter Clerk-E-Mail-Adresse mit einem passenden bestätigten Konto zusammengeführt. Das Team meldet sich nie auf diese Weise an. **Secret leeren** in der Anbieterliste entfernt das gespeicherte Secret, und das Ändern der Frontend-API-URL leert es ebenfalls, also gib das Secret mit der neuen URL erneut ein.

Ob Mitglieder die Zwei-Faktor-Anmeldung nutzen können und welche eingebauten Anbieter angeboten werden, wird bei der Installation festgelegt. In `/control/` sind sie schreibgeschützt, und die Host-Betreiber:innen ändern sie mit dem Befehl `set_login_methods`; siehe [Bereiche und Anmeldeoptionen wählen](help:host-operator/areas-and-sign-in-choices). Die Zwei-Faktor-Anmeldung für das Team ist immer an und kein Schalter.

## Hosting-Anfragen

Auf einer gehosteten Plattform bitten Spaces darum, gehostet zu werden:

1. Öffne **Spaces → Onboarding** in der Plattform-Konsole oder nutze **Hosting-Anfragen** in der Steuerzentrale des Servers.
2. Nimm an, lehne ab (der Grund wird per E-Mail gesendet) oder bitte um Änderungen.
3. Klicke bei einer angenommenen Anfrage auf **Makerspace erstellen**, bestätige deine Identität und fülle das vorausgefüllte Formular aus.

Es wird nichts automatisch erstellt.

> **Wer das tun kann:** der Plattform-Superadmin.
