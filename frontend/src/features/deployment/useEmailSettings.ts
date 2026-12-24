import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { staffRequest } from "../../lib/api";
import { useStaffGet } from "../staff/StaffPanels";
import { emailForm, emailPayload, emailValidation, type EmailForm, type EmailSettings } from "./emailSettings";

const same = (a: EmailForm, b: EmailForm) => JSON.stringify(a) === JSON.stringify(b);

export function useEmailSettings(endpoint: string, queryKey: (string | number)[], platform: boolean) {
  const client = useQueryClient();
  const settings = useStaffGet<EmailSettings>(queryKey, endpoint);
  const [form, setForm] = useState(() => emailForm());
  const [saved, setSaved] = useState(form);
  const baseline = useRef(form);
  useEffect(() => {
    if (!settings.data) return;
    const next = emailForm(settings.data);
    const before = baseline.current;
    baseline.current = next;
    setSaved(next);
    // A neighbouring action (Clear password) also refreshes the settings: what was typed and not saved stays.
    setForm(current => same(current, before) ? next : current);
  }, [settings.data]);
  const save = useMutation({
    mutationFn: async () => {
      const problem = emailValidation(form, settings.data);
      if (problem) throw new Error(problem);
      const payload = emailPayload(form, platform, settings.data);
      return staffRequest<EmailSettings>(endpoint, { method: "PATCH", body: JSON.stringify(payload) });
    },
    onSuccess: () => {
      // Credentials leave component state immediately, including while refetch is pending.
      const kept = { ...form, password: "", credentials: {} };
      baseline.current = kept;
      setForm(kept); setSaved(kept);
      void client.invalidateQueries({ queryKey, exact: true });
    },
  });
  const clearPassword = useMutation({
    mutationFn: () => staffRequest<EmailSettings>(endpoint, { method: "PATCH", body: JSON.stringify({ smtp_password: "" }) }),
    onSuccess: () => { setForm(current => ({ ...current, password: "" })); void client.invalidateQueries({ queryKey, exact: true }); },
  });
  return { settings, form, setForm, save, clearPassword,
    dirty: !same(form, saved),
    validation: emailValidation(form, settings.data),
    discard: () => { setForm(saved); save.reset(); },
  };
}
