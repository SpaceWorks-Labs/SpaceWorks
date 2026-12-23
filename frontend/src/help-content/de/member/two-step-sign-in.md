---
title: Zwei-Faktor-Anmeldung und Passkeys
summary: Schütze dein Konto mit einer Authenticator-App oder einem Passkey und verwalte gemerkte Geräte.
order: 25
keywords: MFA, 2FA, Authenticator, Passkey, Wiederherstellungscodes, Sicherheit, gemerktes Gerät, TOTP, Zwei-Faktor, mfa, 2fa, authenticator, passkey, recovery codes, security, remembered device, totp
---
Die Zwei-Faktor-Anmeldung fragt nach deinem Passwort nach etwas, das nur du hast. Für Mitglieder ist sie optional, für jede Teamrolle erforderlich. Ob Mitglieder sie einschalten können, wurde bei der Installation des Servers festgelegt; ist sie abgeschaltet, sagt die Seite, dass die Zwei-Faktor-Anmeldung in dieser Installation ausgeschaltet ist, und das Team braucht sie trotzdem.

Der Plattform-Superadmin wird nicht zur Einrichtung gezwungen. Schaltet der Superadmin sie ein, fragen die Anmeldung und der Schritt `/control/` jedes Mal danach, solange die Zwei-Faktor-Anmeldung für die Installation eingeschaltet ist.

## Eine Authenticator-App einrichten

1. Öffne **Konto & Zwei-Faktor-Anmeldung** in deinem Benutzermenü oder gehe zu `/mfa`. Die Seite heißt **Kontosicherheit**.
2. Bestätige dein aktuelles Passwort.
3. Tippe auf **Authenticator einrichten**, dann auf **Registrierungs-QR-Code und Schlüssel anzeigen**.
4. Scanne den QR-Code mit deiner Authenticator-App. Geht das nicht, öffne **Scannen geht nicht? Gib diesen Schlüssel ein**.
5. Gib den sechsstelligen Code ein und tippe auf **Verifizieren**.
6. Sichere deine Wiederherstellungscodes mit **Alle Codes kopieren** oder **Codes herunterladen** und tippe dann auf **Ich habe meine Codes gespeichert. Weiter**.

![Screenshot: the Account security page with the authenticator section](screenshot:member-mfa-enrol)

Jeder Wiederherstellungscode funktioniert nur einmal. Bewahre sie sicher und offline auf.

## Einen Passkey hinzufügen

Mit einem Passkey bestätigt dein Handy oder Computer per Fingerabdruck, Gesicht oder PIN, dass du es bist.

1. Suche auf **Kontosicherheit** den Bereich **Passkeys** und tippe auf **Einen Passkey hinzufügen**.
2. Bestätige mit deinem Gerät.
3. Mit **Umbenennen** unterscheidest du deine Passkeys, mit **Entfernen** löschst du einen.
4. Beim nächsten Mal wähle auf dem Anmeldebildschirm **Mit einem Passkey anmelden**.

Das Hinzufügen oder Entfernen eines Passkeys meldet dich auf deinen anderen Geräten ab. Passkeys sind nie erforderlich. Schaltet ein Space sie ab, meldest du dich mit deiner Authenticator-App an, und deine gespeicherten Passkeys bleiben aufgelistet.

## Mit dem zweiten Schritt anmelden

Gib nach deinem Passwort den Code aus deiner App ein und tippe auf **Verifizieren**. Du kannst auch **Stattdessen einen Passkey verwenden** oder **Stattdessen einen Wiederherstellungscode verwenden** wählen.

## Gemerkte Geräte

**Gemerkte Geräte** listet die Browser auf, die eine zusätzliche Anmeldeprüfung bestanden haben. **Vergessen** entfernt einen; bei seiner nächsten Anmeldung wird die Prüfung einfach wieder verlangt. Ein gemerktes Gerät überspringt die Zwei-Faktor-Anmeldung nie.

## Wenn du zum Team gehörst

Jede Teamrolle braucht die Zwei-Faktor-Anmeldung. Wenn dir eine Rolle zugewiesen wird, zeigt ein Banner in der Team-Konsole das Datum, an dem deine dreitägige Schonfrist endet.

1. Tippe auf dem Banner auf **Jetzt einrichten**.
2. Wähle **Ein Passkey** oder **Eine Authenticator-App** und folge den Schritten oben.
3. Du kehrst zur Konsole zurück.

Nach der Schonfrist bleiben die Team-Bildschirme blockiert, bis du sie einrichtest; dein Mitgliederbereich funktioniert weiter. Gerät und Wiederherstellungscodes verloren? Bitte deine Space-Leitung, deinen Authenticator zurückzusetzen.

> **Wer das tun kann:** alle Kontoinhaber:innen. Die Zwei-Faktor-Anmeldung ist für Mitglieder und den Plattform-Superadmin optional und für das Team erforderlich.
