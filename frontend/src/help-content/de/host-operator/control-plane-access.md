---
title: /control/ sicher erreichen
summary: Öffne die Steuerzentrale über den mitgelieferten Proxy mit einer Adress-Zulassungsliste oder über einen SSH-Tunnel.
order: 60
keywords: Steuerzentrale, Control, Proxy, SSH-Tunnel, Zulassungsliste, CIDR, Portweiterleitung, Admin-Zugriff, control plane, control, proxy, ssh tunnel, allow list, cidr, port forward, admin access
---
`/control/` ist standardmäßig nicht über die öffentliche Adresse erreichbar. Wähle einen Weg hinein.

## Über den Proxy

1. Wähle im Installer-Menü Option 6 oder nutze das Einstellungsskript der Steuerzentrale und schalte den Webzugriff ein.
2. Beschränke ihn mit den erlaubten Adressbereichen auf deine eigenen Netzwerke.
3. Öffne `https://<your-domain>/control/`.

## Über einen SSH-Tunnel

1. Schalte den Tunnel-Port ein (automatische HTTPS-Installationen, aktuelle Docker Engine).
2. Leite von deinem Computer mit `ssh -N -L` einen lokalen Port dorthin weiter.
3. Öffne `https://localhost:<port>/control/`. Verwende `localhost`, nicht `127.0.0.1`.

![Screenshot: die Installer-Option für den Zugriff auf die Steuerzentrale](screenshot:op-control-access)

Änderungen werden unter einer Sperre angewendet, und die vorherige `.env` bleibt daneben erhalten. Hinter deinem eigenen Proxy beschränkst du den Pfad stattdessen in diesem Proxy. Schalte die Zwei-Faktor-Anmeldung für den Superadmin ein, bevor du `/control/` öffentlich erreichbar machst, oder bevorzuge den Tunnel.

> **Wer das tun kann:** die Host-Betreiber:innen.
