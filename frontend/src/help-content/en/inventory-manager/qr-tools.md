---
title: QR labels and the scanner
summary: Print QR labels in batches, reprint a lost one, scan to find anything, and revoke a label.
order: 50
keywords: qr, labels, print, batch, reprint, scanner, scan, revoke, sticker, asset, external, existing labels, migrate
---
## Print labels

1. Open **QR Tools** (the page is **QR labels**) and press **New batch**.
2. Give it a title and press **Create batch**.
3. Under **Add labels**, choose the **Label type** (**Item**, **Units**, **Add units**, **Reprint a unit** or **Container**), type to find the item or container, and add it. For units you also set how many and a label prefix.
4. Press **Download all (ZIP)** and print.

To label many items at once, select them in **Inventory** and press **Add to label batch** in the bar that appears. A container's own label can also be shown and printed from its page: **Show label**, then **Print label**.

![Screenshot: a QR print batch with labels added](screenshot:im-qr-batch)

**Reprint a unit** prints a new label for a unit that already exists.

## Scan

1. Open **Scanner** and scan any label.
2. You see the box, item or unit it belongs to. **View contents** lists what's in a box.
3. If a label is lost or copied, press **Revoke QR** and confirm. Print a replacement.

A revoked label stops working everywhere at once.

A box works the same way: open **Containers**, choose the box and press **Give it a new code**, then print its new label. The old label stays revoked, and says so when someone scans it.

## Use labels you already have

If your tools already carry unique QR labels from another system, you don't need to reprint them.

1. Open **Scanner** and scan the label. Space Works says the code isn't linked to anything yet.
2. Press **Create new item** to add the item now (the code is linked when you save it), or **Link to existing item**, pick the item or unit, and press **Confirm link**.

A code that is already linked shows the item it belongs to and keeps that link. A revoked code can't be linked again. To link many labels at once, add a **qr_code** column to a bulk import.

> **Who can do this:** staff with the QR action (Inventory Manager, Space Manager).
