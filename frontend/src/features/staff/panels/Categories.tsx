import { ph, plural, t } from "@lingui/core/macro";
import { RouteLink } from "../../../components/ui/RouteLink";
import { useCrossLink } from "../crossLinks/staffHref";
import { ListLayout } from "../../../components/layouts";
import { inventoryQueryState } from "./inventoryPresentation";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { ConfirmDialog, DataTable, Field, Modal, OverflowMenu } from "../../../components/ui";
import type { DataTableColumn } from "../../../components/ui";
import { staffRequest } from "../../../lib/api";
import { placeFieldErrors } from "../../../lib/api/errors";
import { parseIntegerDraft } from "../../../lib/integerDraft";
import { boxText, shownBoxText, typedNumberOrNaN } from "../../../lib/typedNumber";
import { categoryResults, type Category, type CategoryListResponse, type Makerspace, useStaffGet } from "./shared";
import { invalidatePublicInventory } from "../queryInvalidation";
import { BoxArt } from "../../../components/BoxSpinner";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type CategoryForm = {
  name: string;
  slug: string;
  display_order: string;
  icon: string;
};

const emptyCategoryForm: CategoryForm = {
  name: "",
  slug: "",
  display_order: "",
  icon: "",
};

function categoryPayload(form: CategoryForm, includeSlug: boolean) {
  return {
    name: form.name.trim(),
    ...(includeSlug && form.slug.trim() ? { slug: form.slug.trim() } : {}),
    ...(form.display_order ? { display_order: typedNumberOrNaN(form.display_order) } : {}),
    icon: form.icon.trim(),
  };
}

const formOf = (category: Category): CategoryForm => ({
  name: category.name, slug: category.slug, display_order: String(category.display_order), icon: category.icon ?? "",
});

export function Categories({ makerspace }: { makerspace: Makerspace }) {
  const queryClient = useQueryClient();
  const link = useCrossLink();
  const [addOpen, setAddOpen] = useState(false);
  const [form, setForm] = useState<CategoryForm>(emptyCategoryForm);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editForm, setEditForm] = useState<CategoryForm>(emptyCategoryForm);
  const [deleteTarget, setDeleteTarget] = useState<Category | null>(null);
  const categories = useStaffGet<CategoryListResponse>(
    ["categories", makerspace.id],
    `/admin/makerspace/${makerspace.id}/categories`,
  );
  const invalidateCategories = () => {
    queryClient.invalidateQueries({ queryKey: ["categories", makerspace.id] });
    queryClient.invalidateQueries({ queryKey: ["inventory", makerspace.id] });
    invalidatePublicInventory(queryClient, makerspace.slug);
  };
  const create = useMutation({
    mutationFn: () =>
      staffRequest(`/admin/makerspace/${makerspace.id}/categories`, {
        method: "POST",
        body: JSON.stringify(categoryPayload(form, true)),
      }),
    onSuccess: () => {
      setForm(emptyCategoryForm);
      setAddOpen(false);
      invalidateCategories();
    },
  });
  const update = useMutation({
    mutationFn: (category: Category) =>
      staffRequest(`/admin/categories/${category.id}`, {
        method: "PATCH",
        body: JSON.stringify(categoryPayload(editForm, false)),
      }),
    onSuccess: () => {
      setEditingId(null);
      invalidateCategories();
    },
  });
  const remove = useMutation({
    mutationFn: (category: Category) =>
      staffRequest(`/admin/categories/${category.id}`, {
        method: "DELETE",
      }).catch((error: unknown) => {
        if (error instanceof SyntaxError) return undefined;
        throw error;
      }),
    onSuccess: () => {
      setDeleteTarget(null);
      invalidateCategories();
    },
  });
  const rows = categoryResults(categories.data);
  const edited = rows.find(category => category.id === editingId);
  useUnsavedWork(Boolean(edited && JSON.stringify(editForm) !== JSON.stringify(formOf(edited))));
  // UX-B: an Add 400 sits on the field it names; anything else stays in the alert.
  const createPlaced = placeFieldErrors(create.error, ["name", "slug", "display_order", "icon"]);
  // line-web-04b r6: a new category may leave its order blank (the server's own); a saved order is changed only by a clear number.
  const orderProblem = form.display_order ? parseIntegerDraft(form.display_order, 0).error : null;
  const editOrderProblem = parseIntegerDraft(editForm.display_order, 0).error;
  const startEdit = (category: Category) => {
    setEditingId(category.id);
    setEditForm(formOf(category));
  };
  const columns: DataTableColumn<Category>[] = [
    {
      key: "name",
      header: t`Name`,
      sortable: true,
      render: (category) =>
        editingId === category.id ? (
          <input
            className="desk-input w-full"
            aria-label={t`Name for ${ph({ categoryName: category.name })}`}
            value={editForm.name}
            onChange={(event) => setEditForm((current) => ({ ...current, name: event.target.value }))}
          />
        ) : (
          <span className="font-semibold">{category.name}</span>
        ),
    },
    { key: "slug", header: t`Slug`, sortable: true },
    {
      key: "display_order",
      header: t`Order`,
      sortable: true,
      render: (category) =>
        editingId === category.id ? (
          <span className="grid gap-1"><input
            className="desk-input w-24"
            aria-label={t`Order for ${ph({ categoryName: category.name })}`}
            type="number"
            min={0}
            aria-invalid={editOrderProblem ? true : undefined}
            aria-describedby={editOrderProblem ? "category-order-error" : undefined}
            value={shownBoxText(editForm.display_order)}
            onChange={(event) => { const text = boxText(event.target); setEditForm((current) => ({ ...current, display_order: text })); }}
          />{editOrderProblem ? <span id="category-order-error" className="text-xs text-danger">{editOrderProblem}</span> : null}</span>
        ) : (
          category.display_order
        ),
    },
    {
      key: "icon",
      header: t`Icon`,
      render: (category) =>
        editingId === category.id ? (
          <input
            className="desk-input w-28"
            aria-label={t`Icon for ${ph({ categoryName: category.name })}`}
            value={editForm.icon}
            onChange={(event) => setEditForm((current) => ({ ...current, icon: event.target.value }))}
          />
        ) : (
          category.icon || "-"
        ),
    },
    // IN9: the count opens the stock list narrowed to this category.
    { key: "product_count", header: t`Products`, sortable: true, render: (category) => {
      const href = link("inventory", { category: category.id });
      return href ? <RouteLink className="font-semibold underline" href={href} aria-label={plural(ph({ productCount: category.product_count }), { one: `# item in ${ph({ categoryName: category.name })}`, other: `# items in ${ph({ categoryName: category.name })}` })}>{category.product_count}</RouteLink> : category.product_count;
    } },
    {
      key: "actions",
      header: "",
      render: (category) =>
        editingId === category.id ? (
          <div className="desk-actions flex flex-wrap gap-2">
            <button
              className="desk-button-primary"
              type="button"
              disabled={!editForm.name.trim() || editOrderProblem !== null || update.isPending}
              onClick={() => update.mutate(category)}
            >
              {update.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save`}
            </button>
            <button className="desk-button-ghost" type="button" onClick={() => setEditingId(null)}>
              {t`Cancel`}</button>
          </div>
        ) : (
          <div className="flex items-center gap-2"><button className="desk-button-ghost" onClick={() => startEdit(category)}>{t`Edit`}</button>
          <OverflowMenu label={t`Actions for ${ph({ categoryName: category.name })}`} actions={[{ label: t`Delete`, confirms: true, tone: "danger", disabled: remove.isPending, onClick: () => setDeleteTarget(category) }]} /></div>
        ),
    },
  ];
  const add = { label: t`Add category`, onClick: () => setAddOpen(true) };
  return <ListLayout header={{ title: t`Categories`, subtitle: t`Group the parts in your catalogue.`, primary: add }}
    state={inventoryQueryState(categories, "categories")} isEmpty={!rows.length} empty={{ message: t`No categories yet. Add one to group your catalogue.`, action: add }}
    body={{ kind: "table", table: <DataTable<Category> columns={columns} data={rows} getRowId={row => row.id} /> }}
    detail={<><Modal open={addOpen} onClose={() => setAddOpen(false)} title={t`Add category`}>
        <div className="grid gap-4">
          <Field label={t`Name`} error={createPlaced.on("name")}><input className="desk-input" value={form.name} onChange={(event) => setForm((current) => ({ ...current, name: event.target.value }))} /></Field>
          <Field label={t`Slug`} error={createPlaced.on("slug")}><input className="desk-input" placeholder={t`auto from name`} value={form.slug} onChange={(event) => setForm((current) => ({ ...current, slug: event.target.value }))} /></Field>
          <Field label={t`Order`} error={orderProblem ?? createPlaced.on("display_order")}><input className="desk-input" type="number" min={0} value={shownBoxText(form.display_order)} onChange={(event) => { const text = boxText(event.target); setForm((current) => ({ ...current, display_order: text })); }} /></Field>
          <Field label={t`Icon`} error={createPlaced.on("icon")}><input className="desk-input" value={form.icon} onChange={(event) => setForm((current) => ({ ...current, icon: event.target.value }))} /></Field>
          <button className="desk-button-primary" type="button" disabled={!form.name.trim() || orderProblem !== null || create.isPending} onClick={() => create.mutate()}>
            {create.isPending ? <><BoxArt size={16} mono />{t`Adding…`}</> : t`Add category`}
          </button>
        </div>
      {createPlaced.general ? <p role="alert" className="text-sm text-danger">{createPlaced.general}</p> : null}</Modal>
      {update.error || remove.error ? <p role="alert" className="text-sm text-danger">{(update.error || remove.error)?.message}</p> : null}
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        title={t`Delete category`}
        message={
          deleteTarget
            ? plural(ph({ productCount: deleteTarget.product_count }), { one: `Delete ${ph({ deleteTargetName: deleteTarget.name })}? This will detach # product.`, other: `Delete ${ph({ deleteTargetName: deleteTarget.name })}? This will detach # products.` })
            : ""
        }
        confirmLabel={t`Delete`}
        tone="danger"
        pending={remove.isPending} error={remove.error}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => {
          if (deleteTarget) remove.mutate(deleteTarget);
        }}
      />
    </>} />;
}
