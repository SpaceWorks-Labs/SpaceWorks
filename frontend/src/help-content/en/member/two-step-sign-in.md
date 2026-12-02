---
title: Two-step sign-in and passkeys
summary: Protect your account with an authenticator app or a passkey, and manage remembered devices.
order: 25
keywords: mfa, 2fa, authenticator, passkey, recovery codes, security, remembered device, totp
---
Two-step sign-in asks for something only you have after your password. It is optional for members and required for every staff role. Whether members can turn it on is a choice made when the server was installed; if it was switched off, the page says two-step sign-in is turned off on this deployment, and staff still need it.

The platform superadmin is not forced to enrol. If the superadmin turns it on, signing in and the `/control/` step ask for it every time, as long as two-step sign-in is switched on for the deployment.

## Set up an authenticator app

1. Open **Account & two-step sign-in** from your user menu, or go to `/mfa`. The page is called **Account security**.
2. Confirm your current password.
3. Press **Enroll authenticator**, then **Show enrollment QR and key**.
4. Scan the QR with your authenticator app. If you can't, open **Can't scan? Enter this key**.
5. Type the six-digit code and press **Verify**.
6. Save your recovery codes with **Copy all codes** or **Download codes**, then press **I saved my codes. Continue**.

![Screenshot: the Account security page with the authenticator section](screenshot:member-mfa-enrol)

Each recovery code works once. Keep them somewhere safe and offline.

## Add a passkey

A passkey lets your phone or computer confirm it's you with a fingerprint, face or PIN.

1. On **Account security**, find **Passkeys** and press **Add a passkey**.
2. Confirm with your device.
3. Use **Rename** to tell your passkeys apart, or **Remove** to delete one.
4. Next time, choose **Sign in with a passkey** on the sign-in screen.

Adding or removing a passkey signs you out on your other devices. Passkeys are never required. If a space switches them off, you sign in with your authenticator and your saved passkeys stay listed.

## Signing in with the second step

After your password, enter the code from your app and press **Verify**. You can also choose **Use a passkey instead** or **Use a recovery code instead**.

## Remembered devices

**Remembered devices** lists the browsers that passed an extra sign-in check. **Forget** removes one; its next sign-in simply asks for the check again. A remembered device never skips two-step sign-in.

## If you're staff

Every staff role needs two-step sign-in. When you're given a role, a banner in the staff console shows the date your three-day grace period ends.

1. Press **Set it up now** on the banner.
2. Choose **A passkey** or **An authenticator app** and follow the steps above.
3. You return to the console.

After the grace period, staff screens stay blocked until you set it up; your member area keeps working. Lost your device and your recovery codes? Ask your Space Manager to reset your authenticator.

> **Who can do this:** every account holder. Two-step sign-in is optional for members and the platform superadmin, and required for staff.
