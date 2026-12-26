---
title: Handover desk
group: User guides
order: 90
summary: Work the front desk: hand over accepted requests, lend on the spot, take returns and give out finished jobs.
updated: 2026-11-11
---

# Handover desk

The **Handover** role is for front-desk staff. It holds a narrow set of actions: view inventory, assign a box, issue requests, issue direct loans, take returns, upload evidence and collect finished machine-service jobs. Staff who only hold this role get a short console built around three queues; on a phone it shows as tabs along the bottom.

Every handover is recorded with the scan, the photo and your name. You cannot accept or reject requests, edit inventory, or manage QR labels. Holding another role as well (say, Inventory Manager) opens the full console.

## Your daily loop

```mermaid
flowchart TD
  H["Home: Your handover queues"] --> R["Ready to issue"]
  H --> D["Due returns"]
  H --> P["Pickups"]
  R --> I["Start handover: box scan, card check, items, photo"]
  D --> T["Record return: photo and remark"]
  P --> J["Hand over job: pickup code, Mark collected"]
  W["Walk-in"] --> DH["Direct handout"]
```

## How do I find my work?

1. Open **Home**. **Your handover queues** shows three tiles: **Ready to issue**, **Due returns** and **Pickups**. Press one to open that queue.
2. In **Requests** you see **Ready for handover**, **Active loans** and **History**. You do not see **Pending review**.

## How do I hand over an accepted request?

1. **Requests**, **Ready for handover**, **Start handover**.
2. **Scan container:** scan the box QR.
3. **Check borrower card:** scan or look at the member's card and tick that you checked them against the request.
4. **Check items:** confirm each. Use **Scan items continuously** for QR-tagged tools.
5. **Photo and confirmation:** take the issue photo, add a remark, **Confirm issue**. **Print receipt** if wanted.

Space Works will not issue without a box scan and an issue photo, nor more than was accepted. For a broken unit use **Reject as broken** and choose where it goes.

## How do I lend something on the spot?

1. **Direct handout**, **New handout**.
2. **Borrower card:** **Scan member card** or choose the borrower. For someone with no account, add a walk-in here.
3. **Scan or select tools:** scan each QR, or set quantities for counted items.
4. Take the issue photo and add a remark. **Confirm handout**, **Print receipt**.

**Claim codes** lists codes borrowers can use to link a handout to their account later.

## How do I take something back?

- A request: **Requests**, **Active loans**, **Record return**. Scan the box, check the borrower, mark each item **Returned**, **Damaged** or **Missing**, take the return photo, write the **Return remark**, **Confirm return**.
- A direct handout: open **On loan**, **Return** on the loan, **Check items**, photo, scan QR where needed, return notes, **Submit return**.

A return always needs a photo and notes, and at least one item resolved.

## How do I give out a finished machine job?

1. Open **Pickups** (the page is **Ready to collect**).
2. Check **Waiting** and **Unpaid** at the top and search by name.
3. Check the payment pill: **Paid**, **Unpaid** or **Waived**. Where the space wants payment before pickup, an unpaid job cannot be handed over; settle it in **Payments** first.
4. **Hand over job**, type or scan the **Pickup code** (leave blank only if you know them and hand it over in person), **Mark collected**.

## What if the connection drops?

Normal desk work needs a connection. On a shared kiosk station, work continues from an encrypted local queue; see the [kiosk guide](kiosk.md).

## Related

[Tutorial: Lend your first tool](../tutorials/lend-your-first-tool.md) · [Inventory Manager guide](inventory-manager.md)
