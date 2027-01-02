---
title: Space Works installieren
summary: Führe den Installer aus, beantworte seine Fragen und speichere, was er am Ende ausgibt.
order: 10
keywords: Installation, Installer, Einrichtung, Server, Erstinstallation, Profil, HTTPS, Speicher, Hosting, sudo, install, installer, setup, server, first install, profile, https, storage, hosting, sudo
---
Der Installer richtet Space Works auf einem Linux-Server mit Docker ein. Auf dem Server ändert sich nichts, bevor du die Zusammenfassung bestätigst.

1. Führe den Einzeiler-Installer aus der README des Projekts als Nutzer:in aus, die `sudo` verwenden darf.
2. Wähle die **Hosting**-Form: ein Makerspace, mehrere oder eine gehostete Plattform.
3. Wähle, ob dieser Server die **Website** oder nur die API ausliefert, wie er **HTTPS** bekommt (einfach, automatisch oder dein eigener Proxy) und den **Speicher** (der mitgelieferte Speicher oder dein eigener S3-kompatibler Bucket).
4. Wähle, ob die Steuerzentrale (`/control/`) über das Web erreichbar ist.
5. Beantworte den Rest: deine Webadresse, Organisation und ersten Space, die Zwei-Faktor-Anmeldung für Mitglieder, Anmeldeanbieter, die Bereiche, die dein Space betreibt, den Admin-Login und optionale Zahlungen. Siehe [Bereiche und Anmeldeoptionen wählen](help:host-operator/areas-and-sign-in-choices).
6. Lies die Zusammenfassung und bestätige.
7. Speichere die Adresse und den Login, die der Installer ausgibt. Bewahre die erzeugte `.env`-Datei sicher auf, außerhalb des Servers.

![Screenshot: die Installer-Zusammenfassung vor „Proceed“](screenshot:op-installer)

Er installiert nach `/opt/spaceworks`, sofern du keinen anderen Ordner wählst. Das Standardprofil führt alle Hintergrundaufgaben auf dem Server aus; ein Profil für kostenlose Tarife ist eine eigene Option zum Zuschalten.

> **Wer das tun kann:** die Host-Betreiber:innen mit Administratorzugriff auf den Server.
