import { t } from "@lingui/core/macro";

/** A backend app (`events`) by its translated name; one this list does not know yet shows its label as words. */
export const appLabel = (label: string) => ({ accounts: t`Accounts`, admin_api: t`Admin API`, analytics: t`Analytics`, apiclients: t`API clients`, audit: t`Audit log`,
  backup: t`Backups`, bookings: t`Bookings`, boxes: t`Boxes`, card_designs: t`Card designs`, data_export: t`Data export`, devices: t`Devices`,
  encryption: t`Encryption`, event_reimbursements: t`Event reimbursements`, events: t`Events`, evidence: t`Evidence photos`, forms_schema: t`Forms`,
  hardware_requests: t`Hardware requests`, hosting_requests: t`Hosting requests`, id_programmes: t`ID programmes`, integrations: t`Integrations`,
  inventory: t`Inventory`, machines: t`Machines`, maintenance: t`Maintenance`, maker_formats: t`Maker file formats`, makerspaces: t`Makerspaces`,
  managed_hosting: t`Hosting other makerspaces`, notifications: t`Notifications`, operations: t`Operations`, organizations: t`Organizations`, payments: t`Payments`,
  payments_rail: t`Online payments`, presence: t`Presence`, printing: t`3D printing`, procurement: t`Procurement`, roadmap: t`Roadmap`,
  separability: t`Separability`, shop: t`Shop`, space_controls: t`Space controls`, storage_capabilities: t`Storage`, tenant_migration: t`Space migration`,
  tenant_rls: t`Space data isolation`, warranty: t`Warranty` } as Record<string, string>)[label]
  ?? (label.charAt(0).toUpperCase() + label.slice(1).replace(/_/g, " "));
