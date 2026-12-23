---
title: Machines and machine access
group: Tutorials
order: 60
summary: Add a machine type and machine, give members access, run a session and schedule maintenance.
updated: 2026-12-23
---

# Machines and machine access

**You will finish with** a machine type with one machine, a member who may use it, a timed session on the machine, and a recurring maintenance schedule.

**You need** the **Machines** area switched on (setup suggests yes), a Machine Manager or Space Manager account, and at least one member. The member has to be checked in and have access before a session works.

> **Note** Older versions used certifications and induction events. They are gone. Staff now simply give a member access to a machine. See [Give members machine access](../how-to/machine-access.md).

```mermaid
flowchart LR
  T["Machine type"] --> M["Machine"]
  M --> G["Give members access"]
  G --> S["Member runs a session"]
  M --> Mt["Maintenance schedule"]
  Mt --> L["Overdue: machine locked out"]
  Mt --> D["Log maintenance: unlocked"]
```

## Part 1: Create a machine type and a machine

1. Open **Machines** and press **Add machine type**.

2. Enter the name (for example "Laser cutters"), choose an icon, and choose how use is measured: weight, volume, length, a count or minutes. Press **Create type**.

   **Expected:** the type opens with the tabs **Machines**, **Service queue**, **Queue board**, **Consumables**, **Machine access** and **Settings**.

   > **Note** A machine type groups machines that work the same way and holds their prices and rules. Creating or editing types needs type-configuration rights; managers without them see types read-only. A Machine Manager only sees the types the Space Manager assigned them. **A Machine Manager with no types picked sees no machines.**

3. On the **Machines** tab press **Add machine**, fill in the form and press **Add**. Optionally add a photo and its warranty, then press **Done**.

   **Expected:** the machine is listed. Click it to open its drawer with **Overview**, **Operators**, **Consumables**, **Usage**, **Maintenance**, **Documents**, **Errors**, **Warranty**, **Sessions** and **Access**.

4. Use **Mark running** or **Mark idle** to show its state.

## Part 2: Decide who may use it

5. Train people the way you always do. SpaceWorks does not need a course or a training record.

6. To let every active member use a simple machine, open its **Access** tab and tick **Open to all members**. Then skip to Part 4.

   **Expected:** members can use that machine without being given access. It is off for new machines.

## Part 3: Give a member access

7. Open the type, then **Machine access**. Under **Give machine access**, search for the member and add them. You can add several at once.

8. Set **Access ends** if it should stop on its own, add a note if you like, and press **Give access**.

   **Expected:** the member is listed with **Has access**, and is told. They see it under **Profile & card**, **My machine access**. They are told again a week before an end date.

9. To take it away, press **Revoke access** and confirm. Giving access again renews it.

   > **Tip** For someone without access, an instructor can run a [supervised session](../../frontend/src/help-content/en/machine-manager/supervised-sessions.md) instead.

## Part 4: Run a session

10. Open the type, then **Settings**, then **Machine sessions**. Set the **Longest session** and press **Save**.

11. Open a machine's drawer, choose **Session QR** and **Show QR**. Print it and stick it on the machine.

12. As a checked-in member with access, scan that QR. The page is **Use this machine**. It shows the rate, the longest session and closing time. Press **Start session**, and **Stop session** when finished.

    **Expected:** the machine's **Sessions** view shows the session under **Live**, then under **Closed**.

13. As staff, open the **Sessions** view. Its three lists are **Live**, **To check** and **Closed**. On a session you can **Stop session**, **Confirm**, **Correct time** (minutes and a reason) or **Assign member**. **Start for a member** starts one on someone's behalf.

    **Expected:** a session that was never stopped ends at the longest length, at check-out or at closing time and waits under **To check**. Sessions bill the type's hourly rate only while machine charges are switched on.

## Part 5: Schedule maintenance

14. Open the machine's drawer, then **Maintenance**, and press **New schedule**.

15. Choose the trigger: every so many days, or, where usage meters are on, every so many hours or jobs. Choose whether the next date counts from when it was done or follows a fixed calendar. Press **Create schedule**.

16. When the work is done, press **Log maintenance** (or **Complete maintenance** on a due item), say what was done and add parts and notes.

    **Expected:** the next due date is set from the schedule.

    > **Warning** Overdue maintenance locks the machine. It shows **Locked out** and jobs cannot start on it until the maintenance is logged.

17. For a one-off fix use **Work orders**, **New work order** (what, priority, due date), **Start work**, then **Close work order** with what was done, cost and parts.

18. Under the type's **Settings**, set the **Reminder policy** to warn maintainers before and after a due date. **Maintenance calendar**, then **Create calendar link** gives a personal calendar feed.

19. Hand repairs to a technician: open **Repairs**, triage a report and press **Send to technicians**. A Technician works only the jobs assigned to them. See the [machine manager and technician guide](../user-guides/machine-manager-and-technician.md).

## What you have now

Machines that only the people you chose can use, with a record of every session and every service. To take paid jobs from members, set **Job requests** under the type's **Settings** and read [Run the job queue](../user-guides/machine-manager-and-technician.md#how-do-i-run-the-job-queue). Background reference: [Maintenance reminders](../machine-training-maintenance.md).
