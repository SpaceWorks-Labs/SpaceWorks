---
title: Kostenloses Hosting hinter Cloudflare
summary: Betreibe SpaceWorks auf einer dauerhaft kostenlosen VM oder einem Heimcomputer ohne offene Ports, über einen Cloudflare Tunnel.
order: 14
keywords: Cloudflare, Tunnel, cloudflared, kostenloses Hosting, R2, keine offenen Ports, Heimserver, Installer, cloudflare, tunnel, free hosting, r2, no open ports, home server, installer
---
Die HTTPS-Frage des Installers hat eine vierte Wahlmöglichkeit, **Cloudflare Tunnel**. Der mitgelieferte Stack läuft auf deinem Rechner, ein kleiner Connector (`cloudflared`) baut eine ausgehende Verbindung zu Cloudflare auf, und Besucher:innen erreichen deine Website über Cloudflare. Nichts lauscht auf einem öffentlichen Port.

## Was du brauchst

- Eine Domain im kostenlosen Tarif von Cloudflare und ein Tunnel-Token von Cloudflare (der Installer fragt danach und blendet deine Eingabe aus).
- Cloudflare-R2-Buckets und -Schlüssel für Dateien: Dieser Modus nutzt immer externen Speicher.
- Einen externen E-Mail-Dienst für Anmelde- und Erinnerungsmails.

## Einrichten

1. Starte den Installer und wähle bei der HTTPS-Frage **4) Cloudflare Tunnel**.
2. Gib deine Domain ein und füge das Tunnel-Token ein.
3. Gib die R2-Bucket-Daten für den Dateispeicher ein.
4. Bestätige die Zusammenfassung. Richte in Cloudflare den öffentlichen Hostnamen des Tunnels auf den Connector und prüfe, dass sich die Website über HTTPS öffnet.

![Screenshot: die HTTPS-Auswahl des Installers mit Cloudflare Tunnel](screenshot:ho-cloudflare-tunnel)

## Was sich ändert

- Caddy leitet weiterhin alles weiter und liefert im privaten Netzwerk einfaches HTTP aus; Cloudflare beendet das HTTPS.
- Die Web-Route der Steuerzentrale und die SSH-Tunnel-Option sind in diesem Modus aus.
- Der Server vertraut der Besucheradresse von Cloudflare, damit Ratenbegrenzungen und Sperren die echten Besucher:innen sehen.

Cloudflare Workers allein können das Backend nicht hosten. Die vollständige Schritt-für-Schritt-Anleitung, einschließlich DNS, R2-CORS, Sicherungen und Fehlersuche, steht im Hosting-Leitfaden `docs/hosting/cloudflare-free.md`.

> **Wer das tun kann:** die Host-Betreiber:innen mit Administratorzugriff auf den Server.
