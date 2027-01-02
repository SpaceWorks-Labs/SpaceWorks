import { i18n as core, type MessageDescriptor } from "@lingui/core";

// Phase 8 i18n: this module is also bundled into the service worker, which has neither the
// Lingui macro transform nor an active catalogue. Its copy is therefore written as explicit
// `i18n._({ id, message })` descriptors (the extractor reads them) and rendered through this
// guard, which falls back to the English source wherever no catalogue is active.
export const i18n = {
  _(descriptor: MessageDescriptor & { values?: Record<string, unknown> }): string {
    if (core.locale) return core._(descriptor);
    return (descriptor.message ?? descriptor.id).replace(/\{(\w+)\}/g, (_match, key) => String(descriptor.values?.[key] ?? ""));
  },
};
