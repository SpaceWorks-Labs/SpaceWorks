---
title: Der /control/-Admin
summary: Die Back-Office-Seiten der Plattform, wofür sie da sind und wie du sie sicher erreichst.
order: 110
keywords: Control, Django-Admin, Back-Office, Space archivieren, endgültig löschen, Sicherungsschlüssel, Übungen, Anmeldemethoden, geplante Aufgaben, IP-Regeln, control, django admin, back office, archive space, purge, backup keys, drills, login methods, scheduled tasks, ip rules
---
`/control/` ist das Back-Office der Plattform. Die meiste Alltagsarbeit passiert in der Konsole; `/control/` enthält die selteneren, schwereren Werkzeuge.

## Wofür es da ist

- Die Liste der Spaces: archivieren, Archivierung aufheben, endgültig löschen und Archivierungsanfragen.
- Daten einer Funktion mit Vorschau endgültig löschen.
- Sicherungsschlüssel, Wiederherstellungsübungen und Hinweise.
- Umzugsanfragen auf Selbst-Hosting und Hosting-Anfragen.
- Anmeldemethoden und Social-Anmeldung.
- E-Mail, SMS und Push der Plattform.
- Läufe geplanter Aufgaben, Speicher sowie IP-Erlaubnis- und -Sperrregeln.
- Verschlüsselungsschlüssel pro Space und der Status der zeilenbasierten Sicherheit.

![Screenshot: die Startseite von /control/](screenshot:sa-control)

## Wie du hineinkommst

1. Bitte die Host-Betreiber:innen, den Zugriff zu öffnen, über den Proxy oder einen SSH-Tunnel.
2. Öffne `/control/` und melde dich mit dem Superadmin-Konto an.
3. Hast du die Zwei-Faktor-Anmeldung für dein Konto eingeschaltet, schließe sie in ihrem eigenen Schritt ab.

Standardmäßig ist es nicht über die öffentliche Adresse erreichbar. Die Host-Betreiber:innen schalten den Zugriff über den Proxy oder einen SSH-Tunnel frei; siehe [/control/ sicher erreichen](help:host-operator/control-plane-access). Die Zwei-Faktor-Anmeldung ist für das Superadmin-Konto optional, aber schalte sie ein, bevor du `/control/` öffentlich erreichbar machst. Zerstörerische Aktionen verlangen, dass du deine Identität erneut bestätigst.

> **Wer das tun kann:** nur der Plattform-Superadmin.
