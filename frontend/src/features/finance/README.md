# finance

The staff finance area (overview, ledger, cash in hand, collection sheet, tax, disputes, accounting export) and the
public pay-link page.

## Screens

Main components: `PayLinkPage`, `FinancePanel`, `AccountingExport`, `CancelObligation`, `CashHandoverDialog`,
`CashInHand`, `CollectionSheet`, `CollectionSheetGrid`, `DecisionHistory`, `EventMoneySection`, `FinanceOverview`,
`FyReceiptsSetting`, `GstinCheck`, `LedgerEntriesSection`. 22 smaller components sit beside them.

## Routes

- `/pay/:token`: `PayLinkPage`

On the central site a space's pages carry the prefix `/m/:slug`; on a space's own domain they do not.

## API and query keys

- API modules: `collectionApi.ts`, `eventPayouts/api.ts`, `financeApi.ts`.
- Shared helpers: `staffRequest`, `memberRequest`, `downloadStaffFile`, `staffRequestBlob`, `isSurfaceOff`.
- `queryKey` roots: `finance-event`, `billing-policy`, `billing-tax`, `billing-tax-preview`, `event-payouts`,
`finance`, `makerspace-settings`, `makerspaces`, `member-event-payouts`, `operations-report`, `pay-link`, `staff`.
- Invalidates: `finance`, `finance-event`, `makerspace-settings`, `makerspaces`, `operations-report`, `staff`.

## Who can see it

Staff tab `finance`, for people who may view finance or record payments, and for the people who run one area:
inventory editors, booking, machine and event managers, and the Shop Manager. The server shows each of them only
their own area's money. The pay link is public to whoever holds it.
