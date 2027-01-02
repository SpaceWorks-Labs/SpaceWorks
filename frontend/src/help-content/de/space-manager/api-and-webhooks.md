---
title: API-Zugriff und signierte Webhooks
summary: Verbinde andere Systeme über API-Clients und sende Ereignisse über signierte Webhooks nach außen.
order: 100
keywords: API, API-Client, Secret, Berechtigungsbereiche, Integration, Webhook, Entwickler, Ursprünge, api, api client, secret, scopes, integration, webhook, developer, origins
---
## Einen API-Client erstellen

1. Öffne **API-Zugriff** und drücke **Neuer API-Client**.
2. Gib ihm eine Bezeichnung, wähle die nötigen **API-Berechtigungsbereiche** und trage alle **Erlaubte Browser-Ursprünge** ein.
3. Drücke **API-Client erstellen**.
4. Kopiere das Secret jetzt; es wird nur einmal angezeigt. Drücke **Kopieren** und dann **Erledigt**.

![Screenshot: das Formular „Neuer API-Client“](screenshot:sm-api-client)

Bei einem vorhandenen Client kannst du **Geltungsbereiche bearbeiten**, **Secret erneuern** oder **Löschen** nutzen. **Entwicklerreferenz** zeigt den Code deines Space für die Entwicklung.

Anderes Team sieht stattdessen **API-Zugang anfragen**: Dort beschreibt es, was es braucht, und du entscheidest.

## Signierte Webhooks

1. Öffne **Einstellungen**, dann **Benachrichtigungen**, und wähle **Einen Raum hinzufügen**.
2. Setze **Kanal** auf **Signierter Webhook** und gib die Adresse ein.
3. Wähle das **Payload-Format**. Das neuere strukturierte Format sendet nur IDs, nie persönliche Angaben.
4. Drücke **Raum speichern**.

> **Wer das tun kann:** Die Space-Leitung erstellt Clients und Webhooks. Anderes Team (außer reinem Empfangsteam) kann Zugang anfragen.
