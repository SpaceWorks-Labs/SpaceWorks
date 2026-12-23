---
title: Aktualisieren und den Installer erneut ausführen
summary: Aktualisiere auf ein neues Release, ändere Module oder schalte den Webzugriff auf die Steuerzentrale über das Installer-Menü um.
order: 20
keywords: Update, Upgrade, Release, Installer-Menü, Rollback, Runner, GitHub Actions, Module, Version, update, upgrade, release, installer menu, rollback, runner, github actions, modules, version
---
## Das Installer-Menü

Wenn du den Installer auf einem bereits installierten Server erneut ausführst, bietet er ein Menü statt der Ersteinrichtung:

1. Auf das neueste Release aktualisieren.
2. Nur Module ändern.
3. Aktualisieren, dann Module ändern.
4. Abbrechen (der Standard).
5. Den Runner für automatische Updates installieren oder neu registrieren.
6. Den Webzugriff auf die Steuerzentrale ein- oder ausschalten.

## Manuell aktualisieren

Führe `scripts/update.sh` aus. Es setzt eine Sperre, speichert einen Datenbank-Dump in `backups/`, holt die festgelegten Images, führt Migrationen aus und wartet, bis die App Bereitschaft meldet. Um eine Version festzulegen, übergib sie mit `--version`.

![Screenshot: ein Update, das mit der Bereitschaftsprüfung endet](screenshot:op-update)

Schlägt ein Update fehl, werden die App-Images zurückgerollt, aber bereits ausgeführte Datenbankmigrationen bleiben angewendet. Der Dump vor dem Update enthält nur die Datenbank (keine hochgeladenen Dateien) und wird 14 Tage lang aufbewahrt.

## Automatische Updates

Installiere den Runner mit Option 5 und schalte dann die automatische Bereitstellung in den Einstellungen deines Repositorys ein. Sichere den Runner zuerst ab: Er kann auf deinen Server ausrollen.

> **Wer das tun kann:** die Host-Betreiber:innen.
