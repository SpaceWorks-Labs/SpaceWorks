---
title: Zustandsprüfungen und Protokolle
summary: Prüfe, ob der Server läuft und bereit ist, lies die Protokolle und stelle das Superadmin-Konto wieder her.
order: 70
keywords: Zustand, Bereitschaft, Lebendigkeit, Protokolle, Logs, Überwachung, Metriken, Compose, Fehlersuche, Superadmin wiederherstellen, Passwort zurücksetzen, health, readiness, liveness, logs, monitoring, metrics, compose, troubleshooting, recover superadmin, password reset
---
## Zustand

1. `GET /api/v1/health/` antwortet, wenn die App läuft.
2. `GET /api/v1/health/readiness/` antwortet, wenn sie bereit ist; prüfe das nach Updates und Wiederherstellungen.
3. Die **Plattform-Übersicht** des Superadmins führt die tieferen Prüfungen aus: Sicherungen, externe Kopien, Scheduler, Updates, E-Mail, Speicher und Domain.

Die Bereitschaft schlägt fehl (fail closed), wenn ein Verschlüsselungsschlüssel fehlt oder nicht passt; eine Antwort „vorübergehend nicht verfügbar“ deutet daher oft auf ein Schlüsselproblem hin.

## Protokolle

1. Liste die Container mit dem Compose-Wrapper-Skript in `scripts/` auf.
2. Lies die Protokolle des Backends über denselben Wrapper.
3. Lies nach einem fehlgeschlagenen Update auch die Protokolle der Migrate- und Readiness-Container; fehlgeschlagene einmalige Container bleiben für dich erhalten.
4. Ordne Zeilen über mehrere Dienste hinweg anhand ihrer Request-ID zu. Produktionsprotokolle sind JSON.

Kopiere bei der Untersuchung eines Fehlers die **X-Request-ID** der Antwort, die Uhrzeit, die Route und den Status. Ein Serverfehler zeigt dieselbe ID auf dem Bildschirm als **Reference** an. Suche in den Protokollen von Backend und Workern nach derselben Request-ID. Sichere Vorfallsnachweise, bevor die Container-Protokollrotation sie entfernt. Datensatz-IDs und Fehlerkategorien eignen sich als Diagnosedetails. Zugangsdaten, Kontaktdaten und Freitextnotizen zu Mitgliedern gehören nicht in Anwendungsprotokolle.

![Screenshot: Backend-Protokolle über den Compose-Wrapper](screenshot:op-logs)

Verwende immer den Wrapper statt des einfachen `docker compose` und lies die Protokolle, bevor du irgendetwas neu startest.

## Aus dem Superadmin-Konto ausgesperrt

Vom Server aus können die Host-Betreiber:innen mit den Verwaltungsbefehlen im Self-Hosting-Leitfaden ein neues Passwort für den Superadmin setzen oder seine Zwei-Faktor-Anmeldung zurücksetzen.

> **Wer das tun kann:** die Host-Betreiber:innen.
