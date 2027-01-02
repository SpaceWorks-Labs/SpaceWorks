---
title: Umgebungsschlüssel und ihre Rotation
summary: Die wichtigsten Geheimnisse in .env und wie du die Verschlüsselungsschlüssel sicher rotierst.
order: 40
keywords: Env, Umgebung, Schlüssel, Geheimnis, rotieren, Rotation, PII-Schlüssel, Verschlüsselung, Sicherungsschlüssel, secret_key, env, environment, keys, secret, rotate, rotation, pii key, encryption, backup key, secret_key
---
Der Installer erzeugt jeden Schlüssel in `.env` (nur für die besitzende Person lesbar), und Updates ersetzen sie nie. Geht ein Schlüssel verloren, sind die damit geschützten Daten nicht mehr lesbar, also sichere `.env` außerhalb des Servers.

## Die wichtigsten Schlüssel

- `SECRET_KEY`: signiert Sitzungen. Wird er geändert, werden alle abgemeldet.
- Die Schlüssel für personenbezogene Daten (`PII_MASTER_KEY`, `PII_SEARCH_HASH_KEY`, `ACCOUNT_PII_MASTER_KEY`): verschlüsseln Namen, E-Mail-Adressen und Telefonnummern.
- `AUDIT_MAC_MASTER_KEY`: ermöglicht dem Audit-Protokoll zu belegen, dass es nicht verändert wurde.
- `API_CLIENT_ENC_KEY` und die Schlüssel für Veranstaltungszugangsdaten: verschlüsseln gespeicherte Integrationsgeheimnisse. Rotiere diese nicht leichtfertig.
- Die Datenbankpasswörter.

## Den Hauptschlüssel für personenbezogene Daten rotieren

1. Setze den neuen Schlüssel und verschiebe den alten nach `PII_MASTER_KEY_PREVIOUS`.
2. Starte neu.
3. Verpacke die Schlüssel jedes Space neu (re-wrap) und prüfe, dass es abgeschlossen ist.
4. Entferne den vorherigen Schlüssel und starte erneut neu.

![Screenshot: die Umgebungsreferenz für die Schlüssel für personenbezogene Daten](screenshot:op-env-keys)

Auch das Rotieren des Suchschlüssels braucht eine Wartungspause, weil jeder Suchindex neu aufgebaut wird.

## Den Sicherungsschlüssel rotieren

Setze den neuen Empfänger und nutze dann die Werkzeuge für Sicherungsschlüssel, um zu rotieren, den Status zu prüfen und vorhandene Archive neu zu verschlüsseln.

## Die Schlüssel eines einzelnen Space

Für einen einzelnen Space nutze stattdessen dessen Seite **Verschlüsselungsschlüssel**; siehe [Verschlüsselungsschlüssel und zeilenbasierte Sicherheit](help:host-operator/keys-and-row-level-security).

> **Wer das tun kann:** die Host-Betreiber:innen, auf dem Server.
