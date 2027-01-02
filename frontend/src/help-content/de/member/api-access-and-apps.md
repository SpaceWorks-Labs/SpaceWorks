---
title: Persönliche API-Tokens und verbundene Apps
summary: Gib einem Tool begrenzten Zugriff auf dein Konto und widerrufe ihn, wenn du fertig bist.
order: 95
keywords: persönliches Token, API-Zugriff, verbundene App, OAuth, widerrufen, trennen, personal token, api access, connected app, oauth, revoke, disconnect
---
Öffne dein Kontomenü und wähle **API-Zugriff und verbundene Apps**.

## Ein Token erstellen

1. Gib dem Token unter **Neues persönliches Zugriffstoken** einen wiedererkennbaren Namen.
2. Wähle die Berechtigungen, die das Tool braucht. Team-Berechtigungen gelten für den ausgewählten Space.
3. Bestätige deine Identität, wenn du dazu aufgefordert wirst.
4. Kopiere das Token, sobald es angezeigt wird, und bewahre es im Geheimnisspeicher deines Tools auf.

Kehre zu **API-Zugriff** zurück, um ein Token zu widerrufen, wenn du es nicht mehr brauchst. Mit dem Widerruf werden Anfragen mit diesem Token gestoppt.

## Eine App-Verbindung prüfen

Prüfe vor der Freigabe Name, Ziel und angeforderte Berechtigungen der App. Ihre Anfragen folgen deinen aktuellen Berechtigungen in jedem Space. Trenne die App unter **API-Zugriff**, wenn sie keinen Zugriff mehr braucht.

> **Wer das tun kann:** alle mit einem aktiven persönlichen Konto. Eine Berechtigung für ein Token oder eine App kann deinem Konto keine neue Rolle geben.

![Screenshot: personal API token and connected-app controls, with secret values hidden](screenshot:member-api-access-and-apps)
