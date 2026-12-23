---
title: Die SpaceWorks-Startseite ein- oder ausblenden
summary: Behalte die Produktseite als Startseite deiner Website oder schalte sie aus, damit stattdessen dein Space dort öffnet.
order: 80
keywords: Landingpage, Startseite, Homepage, Produktseite, Funktionen, Hub, apply-settings, HUB_LANDING_ENABLED, landing, front page, home page, product page, features, hub, apply-settings, HUB_LANDING_ENABLED
---
Die Produkt-Landingpage ist unter `/about` erreichbar, solange sie aktiv ist. Deine Startseite zeigt sie, wenn es keine öffentlichen Spaces gibt oder das Backend nicht erreichbar ist; ein öffentlicher Space öffnet dessen Startseite, mehrere öffnen das Verzeichnis. Du kannst die Produkt-Landingpage ausschalten.

Die Landingpage und [Funktionen](/features) enthalten den vollständigen Katalog, der früher in der README stand: jedes Modul und was ohne es passiert, Funktionsschalter, Verbindungen, Integrationen, kostenfreier und kostenpflichtiger Betrieb, Limits und die Einrichtung des öffentlichen Fernsehers. Beide verwenden die Modul- und Funktionsdefinitionen der App. [Dokumentation](/docs) bleibt auf deiner eigenen Domain unter `<domain>/docs`; `docs/MODULES.md` bleibt die Entwicklerreferenz.

## Umschalten

1. Verbinde dich mit dem Server und wechsle in den Installationsordner.
2. Führe `bash scripts/apply-settings.sh --landing off` aus, um sie auszublenden, oder `--landing on`, um sie anzuzeigen. Die Einrichtung stellt diese Frage auch bei der Erstinstallation; der Standard ist ja.
3. Öffne deine Startseite in einem privaten Fenster. Bei ausgeschalteter Seite siehst du die Startseite deines Space, wenn genau ein öffentlicher Space existiert, sonst das Space-Verzeichnis.
4. Öffne `/features`, `/docs` und `/spaces`. Sie funktionieren in beiden Fällen.

![Screenshot: die Startseite, die das Space-Verzeichnis öffnet](screenshot:ho-front-page)

Spaces mit eigener Domain sind nie betroffen. Die Einstellung ist `HUB_LANDING_ENABLED` in der Umgebungsreferenz.

> **Wer das tun kann:** wer den Server betreibt.
