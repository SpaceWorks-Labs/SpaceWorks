import { formatDate } from "../../lib/format";
import { RouteLink } from "../../components/ui/RouteLink";
import { ph, plural, t } from "@lingui/core/macro";
import { useEffect } from "react";

import { ErrorBlock, Callout, EmptyState, StatusPill, TicketCard, Icon } from "../../components/ui";
import { LiveStatus } from "../../components/ui/LiveStatus";
import { StructuredApiError } from "../../lib/api";
import { CardPhotoStatus } from "./memberCard/CardPhotoStatus";
import { CardPhotoUpload } from "./memberCard/CardPhotoUpload";
import { UseProfilePhoto } from "./memberCard/UseProfilePhoto";
import { OfflineCardSave } from "./memberCard/OfflineCardSave";
import { ScanQrView } from "./memberCard/ScanQrView";
import { forgetOfflineCard } from "./memberCard/offlineCard";
import { useCardPreview, useMyMemberCard, useRenameCard } from "./memberCard/api";
import { LogoLoader } from "../../components/LogoLoader";
import { BoxArt } from "../../components/BoxSpinner";
import { useUnsavedWork } from "../../lib/unsavedWork";
import { useServerDraft } from "../../lib/useServerDraft";

/** The member's own ID card: the printed name they control, their photo, and a
 *  watermarked preview of what the front desk will print. */
export function MemberCardPanel(props: PanelProps) {
  return <CardPanel key={props.makerspaceId} {...props} />; // another space, another card: a typed name never moves along (screens-04-r4 F2)
}

type PanelProps = { makerspaceId: number; spaceName?: string; compact?: boolean; cardHref?: string; /** The space's switches; "Use my profile photo" shows unless `cards.profile_photo` is known to be off. */ features?: readonly string[] };

function CardPanel({ makerspaceId, spaceName: givenSpaceName, compact = false, cardHref = "/member/account-portal?section=card", features }: PanelProps) {
  const spaceName = givenSpaceName ?? t`Your makerspace`; // ID-6: translated default
  const card = useMyMemberCard(makerspaceId);
  const rename = useRenameCard(makerspaceId);
  const preview = useCardPreview(makerspaceId);
  const { value: printedName, set: setPrintedName, saved, edited: dirty } = useServerDraft(card.data?.printed_name ?? "");
  useUnsavedWork(dirty);

  const notIssued = card.error instanceof StructuredApiError && card.error.status === 404;
  useEffect(() => {
    if (card.error instanceof StructuredApiError && [400, 401, 403, 404].includes(card.error.status)) forgetOfflineCard();
  }, [card.error]);

  if (card.isLoading) {
    return <LogoLoader label={t`Loading your card…`} size={48} className="min-h-16 py-3" />;
  }
  if (notIssued) {
    return (
      <section className="desk-panel p-5">
        <h2 className="title-panel">{t`Your member card`}</h2>
        <EmptyState message={t`No card issued yet. Ask the front desk for your member card.`} />
      </section>
    );
  }
  // TanStack retains prior data after a failed refetch. Never present that QR as
  // current or offer to save it after the server has refused card access.
  if (card.error || !card.data) {
    return (
      <section className="desk-panel p-5">
        <h2 className="title-panel">{t`Your member card`}</h2>
        <ErrorBlock error={card.error instanceof Error ? card.error : new Error(t`Could not load your card.`)} onRetry={() => { void card.refetch(); }} />
      </section>
    );
  }

  const row = card.data;
  const scannable = row.is_active && row.qr_active && row.qr_image ? row.qr_image : null;

  return (
    <section className="desk-panel p-5">
      <div className="max-w-md"><TicketCard organisation={spaceName} title={row.printed_name} fields={[
        { label: t`Card number`, value: <span className="tabular-nums">{row.card_number}</span> },
        { label: t`Status`, value: <StatusPill label={row.is_active ? t`Active` : t`Revoked`} tone={row.is_active ? "success" : "danger"} /> },
        { label: t`Printed`, value: plural(ph({ printCount: row.print_count }), { one: "# time", other: "# times" }) },
        { label: t`Issued`, value: formatDate(row.issued_at) },
      ]} qr={scannable ? <img src={scannable} alt={t`Your member card QR code`} /> : <div className="flex h-full items-center justify-center rounded-xl bg-surface"><Icon name="User" className="h-16 w-16 text-muted" /></div>}
        caption={row.is_active ? t`Your member card · ask the front desk to scan your printed card.` : t`This card is no longer valid.`} /></div>
      {scannable || compact ? <div className="mt-4 flex flex-wrap gap-3">
        {scannable ? <ScanQrView src={scannable} name={row.printed_name} /> : null}
        {compact ? <RouteLink className="desk-button w-full sm:w-auto" href={cardHref}>{t`View your member card`}</RouteLink> : null}
      </div> : null}
      {!row.is_active ? <div className="mt-4"><Callout size="panel" tone="danger" lead={t`This card was revoked.`} body={t`Ask staff for a new one.`} /></div> : null}
      {!compact ? <>
      <label className="mt-6 block text-sm font-medium text-ink" htmlFor="member-card-printed-name">
        {t`Name printed on the card`}</label>
      <input
        id="member-card-printed-name"
        className="desk-input mt-1 w-full max-w-md"
        value={printedName}
        onChange={(event) => setPrintedName(event.target.value)}
      />
      <div className="desk-actions mt-3 flex flex-wrap gap-2 [&>button]:flex-1 sm:[&>button]:flex-none">
        <button
          className="desk-button-brand"
          type="button"
          disabled={rename.isPending || !printedName.trim()}
          onClick={() =>
            rename.mutate(printedName.trim(), { onSuccess: () => saved(printedName) })
          }
        >
          {rename.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save name`}
        </button>
        <button
          className="desk-button-ghost"
          type="button"
          disabled={preview.isPending}
          onClick={() => {
            const tab = window.open("about:blank", "_blank");
            if (tab) tab.opener = null;
            preview.mutate(tab);
          }}
        >
          {preview.isPending ? <><BoxArt size={16} mono />{t`Preparing…`}</> : t`Preview card (PDF)`}
        </button>
      </div>
      {rename.isSuccess && !dirty ? <LiveStatus className="mt-2 text-sm text-success-ink">{t`Name saved. The next card we print will use it.`}</LiveStatus> : null}
      {rename.error ? (
        <p className="mt-2 text-sm text-danger" role="alert">
          {rename.error instanceof Error ? rename.error.message : t`Could not save that name.`}
        </p>
      ) : null}
      {preview.error ? (
        <p className="mt-2 text-sm text-danger" role="alert">
          {preview.error instanceof Error ? preview.error.message : t`Could not open the preview.`}
        </p>
      ) : null}

      <CardPhotoStatus card={row} />
      <CardPhotoUpload
        makerspaceId={makerspaceId}
        photoSet={row.photo_set}
        consentAt={row.photo_consent_at}
      />
      {row.is_active && (!features || features.includes("cards.profile_photo")) ? <UseProfilePhoto makerspaceId={makerspaceId} /> : null}
      <OfflineCardSave card={row} space={spaceName} checkedAt={card.dataUpdatedAt} />
      </> : null}
    </section>
  );
}
