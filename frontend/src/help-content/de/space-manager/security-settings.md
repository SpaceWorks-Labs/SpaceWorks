---
title: Sicherheitseinstellungen für deinen Space
summary: Sitzungsdauer, Inaktivitäts-Timeout, Prüfungen ungewöhnlicher Anmeldungen, CAPTCHA, Passkeys und die Netzwerk-Zulassungsliste fürs Team.
order: 50
keywords: Sicherheit, Sitzung, Inaktivitäts-Timeout, CAPTCHA, IP-Zulassungsliste, Netzwerk, Passkeys, Risikoprüfung, gemerktes Gerät, Sperre, security, session, idle timeout, captcha, ip allow-list, network, passkeys, risk check, remembered device, lock
---
**Sicherheit** enthält die Anmelderegeln für deinen Space. Jede Änderung verlangt, dass du deine Identität bestätigst, und wird im Audit-Protokoll festgehalten.

## Die Einstellungen

- **Ungewöhnliche Anmeldungen prüfen**: bei einem neuen Gerät oder Netzwerk eine zusätzliche Prüfung verlangen. Standardmäßig an.
- **Geprüftes Gerät merken für (Tage)**: 1 bis 90.
- **Sitzungsdauer fürs Team (Stunden)**: wie lange eine Team-Anmeldung gilt, 1 bis 720.
- **Inaktivitäts-Timeout fürs Team (Minuten)**: Team nach Inaktivität abmelden; 0 schaltet es aus.
- **CAPTCHA bei der Anmeldung**: **Aus**, **Nach fehlgeschlagenen Versuchen** oder **Immer**. Es funktioniert auf der verifizierten Domain deines Space.
- **Passkeys erlauben**: standardmäßig an. Passkeys können nicht verpflichtend gemacht werden.
- **IP-Zulassungsliste für das Team**: Netzwerke, aus denen das Team die Konsole nutzen darf. Leer bedeutet jedes Netzwerk.

## Eine Einstellung ändern

1. Öffne **Sicherheit**.
2. Gib den neuen Wert ein oder wähle eine Option und wähle dann **Speichern**.
3. Bestätige deine Identität, wenn du dazu aufgefordert wirst.

Gib für die Zulassungsliste ein Netzwerk wie `203.0.113.0/24` unter **Ein Netzwerk hinzufügen** ein, wähle **Hinzufügen** und dann **Liste speichern**. Achte darauf, dass dein eigenes Netzwerk zuerst darauf steht.

![Screenshot: the Security page with Sign-in requirements](screenshot:sm-security)

## Plattformsperren

Die Plattformverwaltung kann eine Einstellung sperren. Eine gesperrte Einstellung zeigt, was sie erlaubt, und du kannst sie nur strenger machen. Die Zwei-Faktor-Anmeldung fürs Team ist eine Plattformregel und immer an.

## Zugriff auf personenbezogene Daten

**Plattformzugriff auf personenbezogene Daten** listet jedes Mal auf, wenn die Plattformverwaltung ein Fenster geöffnet hat, um die personenbezogenen Angaben deines Space zu sehen, mit ihrer Begründung.

> **Wer das tun kann:** die Space-Leitung dieses Space und die Plattformverwaltung. Sicherheitseinstellungen können an niemand anderen übergeben werden.
