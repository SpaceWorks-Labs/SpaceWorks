---
title: Die Plattform-Übersicht
summary: Alle Spaces auf einen Blick: Probleme, Nutzung, Zustand des Schedulers, Sicherungen und Auswertungen.
order: 30
keywords: Plattform-Übersicht, Probleme, Prüfungen, Nutzung, Limits, Scheduler, Auswertungen, Sicherungsstatus, Zustand, platform dashboard, problems, checks, usage, limits, scheduler, analytics, backup status, health
---
1. Öffne die **Plattform-Übersicht**.
2. Lies die Anzahl der Spaces sowie die Summen zu Zustellung und Nutzung.
3. Sieh dir die **Probleme** an: Jede Prüfung zeigt OK, Warnung oder Fehler. Klicke bei einem Eintrag auf **In der Steuerzentrale öffnen**, um ihn zu bearbeiten.
4. Klicke auf **Prüfungen jetzt ausführen**, um erneut zu prüfen. Die Prüfungen laufen außerdem alle 15 Minuten von selbst.
5. Vergleiche die Spaces mit **Nutzung des Makerspace**, **Hintergrundaufgaben** und **Auswertungen**.
6. Die Leiste **Sicherungsstatus** verlinkt auf die Sicherungseinstellungen.

![Screenshot: die Plattform-Übersicht mit Problemen](screenshot:sa-dashboard)

**Nutzung & Limits** zeigt auf einer gehosteten Plattform die Nutzung jedes Space im Verhältnis zu seinem Tarif. Gehe jedem Fehler nach, bevor du die Bereitstellung das nächste Mal änderst.

## Plattformübersicht und Spaces

Die Plattform-Übersicht hat außerdem die Ansichten **Plattformübersicht** und **Plattform-Einblicke**. Wähle in der **Plattformübersicht** den Zeitraum und öffne einen Space aus einer Domänentabelle. Der Link zu den Berichten ist verfügbar, wo dieser Space Berichte aktiviert hat.

**Plattform-Einblicke** zeigt nur Zahlen, nie Namen, Nachrichten oder Zugangsdaten, für ein Fenster von 1 bis 30 Tagen (standardmäßig 30): Wachstum bei Konten und Spaces, Verbreitung der Zwei-Faktor-Anmeldung im Team, Zustand von Organisationen und Postausgang sowie drei weitere Gruppen. **Aktivität** zählt durchgeführte Veranstaltungen, Anmeldungen, Check-ins, Feedback-Antworten und gesendete Rundnachrichten, mit den Zielgruppenbezeichnungen der letzten Rundnachrichten. **Sicherheit** zählt unbestätigte Konten, Konten mit Passkey, Konten pro Anmeldemethode, sensible Audit-Aktionen im Zeitraum und API-Clients (aktiv, widerrufen, bei Secret-Rotation, im Zeitraum unbenutzt). **Speicher** zeigt den insgesamt belegten Speicher, die Anzahl der Spaces und die fünf größten.

Öffne **Spaces** für **Zustand**, **Onboarding** und **Ankündigungen**. Die Karten unter Zustand haben die Bedienelemente **Details**, **Konsole öffnen** und **Verwalten**. Siehe [Zustand von Spaces, Dienstpausen und Schließung](help:superadmin/space-lifecycle) zu Sperrung, Schreibschutz, Eigentum und Archivierungsplänen.

**Web-Telemetrie** unter den Plattform-Auswertungen steuert die zentrale öffentliche Website. Jeder Space hat eigene
Einstellungen; Plattformvorgaben sind kein Ersatz für die Websites der Spaces. Anbieter bleiben aus, bis sie konfiguriert
und bestätigt sind. Externe Ziele brauchen die Freigabe der Betreiber:innen und eine passende Content Security Policy.

> **Wer das tun kann:** der Plattform-Superadmin. Auf der eigenen Domain einer Einzel-Space-Installation ausgeblendet.
