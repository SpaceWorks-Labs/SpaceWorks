import { ph, plural, t } from "@lingui/core/macro";
import type { Key } from "react";

import { Badge, DataTable, OverflowMenu, RelativeTime, type DataTableColumn } from "../../../../components/ui";
import { formatDate } from "../../../../lib/format";
import { revokeReasonLabel } from "./cardReasons";
import type { CardStatus, MemberCard } from "./types";

/** The two words the server sends in place of a date. */
const validUntilWords = (): Record<string, string> => ({ "No end date": t`No end date`, Expired: t`Expired` });

export function CardsTable({
  cards,
  status,
  loading,
  selectedIds,
  onSelectionChange,
  printingCardId,
  onPrint,
  onReissue,
  onRevoke,
  rowActions,
}: {
  cards: MemberCard[];
  status: CardStatus;
  loading: boolean;
  selectedIds: number[];
  onSelectionChange: (ids: number[]) => void;
  printingCardId: number | null;
  onPrint: (card: MemberCard) => void;
  onReissue: (card: MemberCard) => void;
  onRevoke: (card: MemberCard) => void;
  /** Card-engine actions for an active card (download, email, photo request). */
  rowActions?: (card: MemberCard) => { label: string; onClick: () => void; confirms?: boolean }[];
}) {
  const columns: DataTableColumn<MemberCard>[] = [
    {
      key: "card_number",
      header: t`Card number`,
      sortable: true,
      render: (card) => <span className="tabular-nums text-xs">{card.number_display || card.card_number}</span>,
    },
    { key: "printed_name", header: t`Name`, sortable: true },
    {
      key: "valid_until",
      header: t`Valid until`,
      render: (card) => <span className="text-xs text-muted">{/^\d{4}-\d{2}-\d{2}$/.test(card.valid_until) ? formatDate(card.valid_until) : validUntilWords()[card.valid_until] ?? (card.valid_until || "—")}</span>,
    },
    {
      key: "is_active",
      header: t`Status`,
      render: (card) =>
        card.is_active ? (
          <Badge tone="success">{t`Active`}</Badge>
        ) : (
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone="danger">{t`Revoked`}</Badge>
            {card.revoked_reason ? (
              <span className="text-xs text-muted">{revokeReasonLabel(card.revoked_reason)}</span>
            ) : null}
            {card.revoked_note ? (
              <span className="w-full whitespace-pre-line break-words text-xs text-muted">{card.revoked_note}</span>
            ) : null}
          </span>
        ),
    },
    {
      key: "print_count",
      header: t`Prints`,
      sortable: true,
      render: (card) => (
        <span className="text-xs text-muted">
          {card.print_count || card.last_printed_at ? plural(ph({ prints: card.print_count }), { one: "# print", other: "# prints" }) : t`Never printed`}
          {card.last_printed_at ? <>{" · "}<RelativeTime date={card.last_printed_at} /></> : null}
        </span>
      ),
    },
    {
      key: "photo_set",
      header: t`Photo`,
      render: (card) => <span className="flex flex-wrap items-center gap-1">
        {card.photo_review_state === "pending" ? <Badge tone="warn">{t`awaiting approval`}</Badge>
          : card.photo_review_state === "rejected" ? <Badge tone="danger">{t`photo rejected`}</Badge>
          : card.photo_request_open ? <Badge tone="warn">{t`update asked`}</Badge>
          : card.photo_set ? <Badge tone="neutral">{t`on file`}</Badge> : <span className="text-xs text-muted">{t`No photo`}</span>}
        {card.photo_reprint_needed ? <Badge tone="warn">{t`reprint needed`}</Badge> : null}
      </span>,
    },
    {
      key: "actions",
      header: t`Actions`,
      render: (card) => (
        <div className="desk-actions flex flex-wrap gap-2">
          <button
            className="desk-button-ghost"
            type="button"
            disabled={printingCardId === card.id}
            onClick={() => onPrint(card)}
          >
            {printingCardId === card.id ? t`Preparing…` : t`Print`}
          </button>
          {card.is_active ? (
            <>
              <OverflowMenu label={t`Actions for ${ph({ printedName: card.printed_name })}`} actions={[
                ...(rowActions ? rowActions(card) : []),
                { label: t`Reissue`, confirms: true, onClick: () => onReissue(card) },
                { label: t`Revoke`, confirms: true, tone: "danger", onClick: () => onRevoke(card) },
              ]} />
            </>
          ) : null}
        </div>
      ),
    },
  ];

  // Selection only exists on the active list: the sheet endpoint prints active cards, so
  // offering checkboxes on revoked rows would build a selection the print refuses.
  const selection =
    status === "active"
      ? { selectedIds, onSelectionChange: (ids: Key[]) => onSelectionChange(ids.map(Number)) }
      : {};

  return (
    <DataTable
      columns={columns}
      data={cards}
      loading={loading}
      skeletonCols={7}
      emptyTitle={status === "active" ? t`No active cards` : t`No revoked cards`}
      emptyDescription={
        status === "active"
          ? t`Issue a card from the Issue tab.`
          : t`Revoked cards stay listed here for the audit trail.`
      }
      {...selection}
    />
  );
}
