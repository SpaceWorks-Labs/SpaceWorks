---
title: Einen Space auf einen anderen Server verschieben
summary: Verschiebe einen Space zwischen zwei Space-Works-Servern oder übergib ihn an seinen eigenen selbst gehosteten Server.
order: 90
keywords: Mandantenmigration, Space verschieben, übertragen, Selbst-Hosting, Export, Import, Umschalten, Fingerabdruck, Offenlegung, tenant migration, move space, transfer, self-host, export, import, cut over, fingerprint, disclosure
---
## Zwischen zwei Servern, die du betreibst

Öffne **Einen Space verschieben** auf beiden Servern und arbeite die Schritte der Reihe nach ab:

1. **Offenlegung prüfen** (Quelle): Genehmige genau, wessen persönliche Daten mitreisen.
2. **Installationen festschreiben**: Vergleiche die Fingerabdrücke außerhalb der App mit der anderen Betreiberseite.
3. **Export verschlüsseln** (Quelle).
4. **Importieren und auflösen** (Ziel): Entscheide für jede Person: mit einem bestehenden Konto verknüpfen, als Gast ohne Konto behalten oder zurückhalten.
5. **Prüfen & übernehmen** (Ziel).
6. **Umschalten**: Die Quelle nimmt keine Änderungen mehr an, und das Ziel geht live.

![Screenshot: die Schritte von „Einen Space verschieben“](screenshot:sa-tenant-migration)

Es ist eine Einbahnstraße. Der Quell-Space wird archiviert, nicht gelöscht, und es ist immer nur ein Server beschreibbar. Die Anmeldungen des Teams reisen mit dem Space.

### Wenn es nicht klappt

- Der Import ist fehlgeschlagen oder nicht mehr gewünscht: Wähle auf dem neuen Server **Import von** *(Name des Space)* **endgültig beenden** und bringe die Abbruchbestätigung zum alten Server, **Daten & Wiederherstellung**, **Verschobene Spaces**. Wird der Import dort nicht mehr aufgeführt, wähle **Abbruchbestätigung signieren**. Danach kann das Archiv auf dem neuen Server nie mehr live gehen: Um den Space später zu verschieben, exportiere ihn neu.
- Der neue Server ist endgültig weg: Wähle unter **Verschobene Spaces** die Schaltfläche *(Name des Space)* **ohne Bestätigung wieder öffnen**. Stelle sicher, dass die andere Kopie abgeschaltet ist, denn zwei aktive Kopien lassen sich nicht zusammenführen. Taucht der verlorene Server wieder auf, halte ihn für alle außer dir geschlossen. Ist die Kopie noch nicht aktiv, beende ihren Import endgültig. Ist sie schon aktiv, archiviere sie dort; eine Bestätigung ist nicht nötig.
- Der Space ist nur pausiert: Wähle im letzten Schritt **Wieder öffnen**, sobald die Pause abgelaufen oder der Export fertig ist. Vorher exportierte Dateien lassen sich nicht mehr verwenden.

## Ein Space zieht auf seinen eigenen Server

Eine Space-Leitung fragt es unter **Sicherung & Wiederherstellung**, **Auf deinen eigenen Server verschieben** an.

1. Wähle unter **Plattform > Daten & Wiederherstellung > Umzüge auf Selbst-Hosting** neben der Anfrage **Genehmigen…** (oder **Ablehnen …**).
2. Wähle **Exportieren…**, öffne den Zugriff auf personenbezogene Daten, wenn du danach gefragt wirst, füge den Verschlüsselungsschlüssel des neuen Servers ein und wähle **Export starten**.
3. Lade das verschlüsselte Archiv herunter und gib es mit seiner Prüfsumme an die Betreiberseite des neuen Servers weiter.
4. Lösche die Datei von diesem Server und archiviere den Space, sobald der Umzug bestätigt ist.

Bei jedem Schritt musst du deine Identität erneut bestätigen. Solange der Export läuft, kann niemand den Space ändern: etwa 15 Minuten, dazu die Zeit zum Kopieren der Daten.

> **Wer das tun kann:** der Plattform-Superadmin auf jedem Server.
