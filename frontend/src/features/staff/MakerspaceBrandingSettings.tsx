import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { SettingsEditorActions } from "./SettingsEditorActions";
import { SettingsRow } from "../../components/ui";
import { useEffect, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { ImageUploader } from "./ImageUploader";
import { MakerspaceThemeSettings } from "./MakerspaceThemeSettings";
import type { Makerspace } from "./StaffPanels";

type Props = {
  makerspace: Makerspace;
  settings?: Makerspace;
  loading: boolean;
};

export function MakerspaceBrandingSettings({ makerspace, settings, loading }: Props) {
  const queryClient = useQueryClient();
  const currentRegisteredName = settings?.name ?? makerspace.name;
  const [registeredNameInput, setRegisteredNameInput] = useState(currentRegisteredName);
  const [displayNameInput, setDisplayNameInput] = useState("");
  const currentDisplayName = settings?.branding_config?.display_name ?? "";

  useEffect(() => {
    setRegisteredNameInput(currentRegisteredName);
  }, [currentRegisteredName, makerspace.id]);

  useEffect(() => {
    setDisplayNameInput(currentDisplayName);
  }, [currentDisplayName, makerspace.id]);

  const refreshBranding = () => {
    queryClient.invalidateQueries({ queryKey: ["makerspace-settings", makerspace.id] });
    queryClient.invalidateQueries({ queryKey: ["makerspaces"] });
    queryClient.invalidateQueries({ queryKey: ["staff", "makerspaces"] });
    for (const key of ["public-makerspaces", "tenant-bootstrap", "runtime-tenant", "runtime-tenant-origin", "member"])
      void queryClient.invalidateQueries({ queryKey: [key] });
  };

  const updateRegisteredName = useMutation({
    mutationFn: (value: string) =>
      staffRequest<Makerspace>(`/admin/makerspaces/${makerspace.id}`, {
        method: "PATCH",
        body: JSON.stringify({ name: value }),
      }),
    onSuccess: refreshBranding,
  });

  const updateDisplayName = useMutation({
    mutationFn: (value: string) =>
      staffRequest<Makerspace>(`/admin/makerspaces/${makerspace.id}`, {
        method: "PATCH",
        body: JSON.stringify({ public_display_name: value }),
      }),
    onSuccess: refreshBranding,
  });

  const trimmedRegisteredName = registeredNameInput.trim();
  const registeredNameChanged = trimmedRegisteredName !== currentRegisteredName.trim();
  const registeredNameSaveDisabled =
    loading || updateRegisteredName.isPending || !trimmedRegisteredName || !registeredNameChanged;
  const trimmedDisplayName = displayNameInput.trim();
  const displayNameChanged = trimmedDisplayName !== currentDisplayName.trim();
  const displayNameSaveDisabled = loading || updateDisplayName.isPending || !displayNameChanged;

  return <>
    <SettingsRow label={t`Logo`} helper={t`Use your makerspace logo on public pages. Without one, the makerspace name becomes the wordmark.`}><ImageUploader
          endpoint={`/admin/makerspace/${makerspace.id}/logo`}
          currentUrl={settings?.logo_url}
          label={t`Logo`}
          fit="contain"
          onChanged={refreshBranding}
        /></SettingsRow>
    <SettingsRow label={t`Banner`} helper={t`Show a wide banner above your makerspace home and on its public listing card.`}><ImageUploader
          endpoint={`/admin/makerspace/${makerspace.id}/cover`}
          currentUrl={settings?.cover_image_url}
          label={t`Banner (wide image)`}
          shape="wide"
          onChanged={refreshBranding}
        /></SettingsRow>
    <SettingsRow label={t`Registered name`} helper={t`The official name used across Space Works.`}><form
          className="@container grid min-w-0 gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (!registeredNameSaveDisabled) {
              updateRegisteredName.mutate(trimmedRegisteredName);
            }
          }}
        >
          <label className="text-sm font-semibold text-ink" htmlFor="registered-name">
            {t`Registered name`}</label>
          <input
            id="registered-name"
            className="desk-input"
            value={registeredNameInput}
            disabled={loading}
            onChange={(event) => setRegisteredNameInput(event.target.value)}
          />
          <p className="text-xs text-muted">
            {t`The official name of this makerspace. Used across the app and as the public wordmark when no logo or public display name is set.`}</p>
          <div>
            <SettingsEditorActions dirty={registeredNameChanged} onDiscard={() => setRegisteredNameInput(currentRegisteredName)} pending={updateRegisteredName.isPending} disabled={registeredNameSaveDisabled} />
          </div>
          {updateRegisteredName.error ? (
            <p role="alert" className="text-sm text-danger">{updateRegisteredName.error.message}</p>
          ) : null}
        </form></SettingsRow>
    <SettingsRow label={t`Public display name`} helper={t`Leave blank to use the registered name.`}><form
          className="@container grid min-w-0 gap-2"
          onSubmit={(event) => {
            event.preventDefault();
            if (!displayNameSaveDisabled) {
              updateDisplayName.mutate(trimmedDisplayName);
            }
          }}
        >
        <label className="text-sm font-semibold text-ink" htmlFor="public-display-name">
          {t`Public display name`}</label>
        <input
          id="public-display-name"
          className="desk-input"
          placeholder={makerspace.name}
          value={displayNameInput}
          disabled={loading}
          onChange={(event) => setDisplayNameInput(event.target.value)}
        />
        <p className="text-xs text-muted">
          <Trans>Shown on this makerspace's public pages. Leave blank to use the registered name (<span className="font-semibold text-ink">{ph({ makerspaceName: makerspace.name })}</span>).</Trans>
        </p>
        <div>
          <SettingsEditorActions dirty={displayNameChanged} onDiscard={() => setDisplayNameInput(currentDisplayName)} pending={updateDisplayName.isPending} disabled={displayNameSaveDisabled} />
        </div>
        {updateDisplayName.error ? (
          <p role="alert" className="text-sm text-danger">{updateDisplayName.error.message}</p>
        ) : null}
        </form></SettingsRow>
    <MakerspaceThemeSettings makerspace={makerspace} settings={settings} loading={loading} />
  </>;
}
