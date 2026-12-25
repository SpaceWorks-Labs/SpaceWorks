import { readFileSync } from "node:fs";
import { URL as NodeURL } from "node:url";
import type { QueryClient } from "@tanstack/react-query";
import * as ts from "typescript";
import { expect, it, vi } from "vitest";
import { invalidateInventoryViews, invalidatePublicInventory } from "./queryInvalidation";

const hooks = [
  ["panels/InventoryWorkspace.tsx", "create", "invalidate"],
  ["panels/InventoryWorkspace.tsx", "update", "invalidate"],
  ["panels/useStockWrites.ts", "adjust", "invalidate"],
  ["panels/useStockWrites.ts", "moveToFix", "invalidate"],
  ["panels/InventoryPanelParts.tsx", "action", "invalidateInventoryViews"],
  ["panels/NeedsFixShelf.tsx", "act", "invalidateInventoryViews"],
  ["panels/StocktakeSessionPanel.tsx", "action", "invalidateInventoryViews"],
  ["panels/useStockTransfer.ts", "create", "invalidateInventoryViews"],
  ["panels/ProcurementMoveModal.tsx", "moveHardware", "invalidateInventoryViews"],
  ["panels/ProcurementMoveModal.tsx", "movePrinting", "invalidateInventoryViews"],
  ["panels/BulkImport.tsx", "syncMutation", "refreshInventory"],
  ["panels/TrackingConversionDialog.tsx", "convert", "refresh"],
  ["panels/useQrBatchBuilder.ts", "generateAssets", "invalidateInventoryViews"],
  ["panels/useStaffScanner.ts", "moveAsset", "invalidateInventoryViews"],
  ["panels/ConsumablesPanel.tsx", "use", "invalidateInventoryViews"],
  ["panels/machine/ConsumablesTab.tsx", "log", "onLogged"],
  ["DirectLoans.tsx", "issue", "invalidateInventoryViews"],
  ["useDirectLoanReturn.ts", "returnLoan", "invalidateInventoryViews"],
  ["handover/DirectHandoverWizard.tsx", "issue", "invalidateInventoryViews"],
  ["handover/HandoverWizard.tsx", "mutation", "invalidateRequestQueues"],
  ["panels/RequestCancelDialog.tsx", "cancel", "invalidateRequestQueues"],
  ["panels/ProblemReportCard.tsx", "triage", "onTriaged"],
  ["panels/RefillConsumableDialog.tsx", "refill", "onDone"],
  ["panels/MarkBoughtDialog.tsx", "save", "onDone"],
  ["shop/ShopPos.tsx", "sell", "invalidateInventoryViews"],
  ["../members/MemberRequestWithdraw.tsx", "withdraw", "invalidateInventoryViews"],
  ["../inventory/PublicSelfCheckoutPage.tsx", "loanMutation", "invalidatePublicInventory"],
  ["../inventory/PublicToolScanPanel.tsx", "checkout", "invalidatePublicInventory"],
  ["../inventory/PublicToolScanPanel.tsx", "returnTool", "invalidatePublicInventory"],
] as const;

function source(file: string) {
  return readFileSync(new NodeURL(file, import.meta.url), "utf8");
}

function successCallback(file: string, mutation: string) {
  const tree = ts.createSourceFile(file, source(file), ts.ScriptTarget.Latest, true);
  function visit(node: ts.Node): ts.Expression | undefined {
    if (ts.isVariableDeclaration(node) && node.name.getText() === mutation && node.initializer
      && ts.isCallExpression(node.initializer) && node.initializer.expression.getText() === "useMutation") {
      const [options] = node.initializer.arguments;
      if (options && ts.isObjectLiteralExpression(options)) {
        const success = options.properties.find(property => property.name?.getText() === "onSuccess");
        if (success && ts.isPropertyAssignment(success)) return success.initializer;
      }
    }
    return ts.forEachChild(node, visit);
  }
  return visit(tree)?.getText() ?? "";
}

it.each(hooks)("%s refreshes inventory after %s succeeds", (file, mutation, handler) => {
  expect(successCallback(file, mutation)).toMatch(new RegExp(`^${handler}$|\\b${handler}\\s*\\(`));
});

it("keeps stock-changing callbacks wired to the central invalidation", () => {
  const workspace = source("panels/InventoryWorkspace.tsx");
  expect(workspace).toMatch(/const invalidate = \(\) => \{\s*void queryClient\.invalidateQueries\(\{ queryKey: allowancesKey\(makerspace\.id\) \}\);\s*(?:void queryClient\.invalidateQueries\(\{[^}]*\}\);\s*)*(?:return )?invalidateInventoryViews\(/);
  expect(workspace).toContain("useInventoryArchive(invalidate,");
  // The two stock writes live in their own hook: it gets the same function, and a saved correction still calls it.
  expect(workspace).toMatch(/useStockWrites\(\{[^}]*\binvalidate,\s*onAdjusted: updated => \{[^}]*\binvalidate\(\);/);
  expect(successCallback("panels/useStockWrites.ts", "adjust")).toContain("onAdjusted(item)");
  expect(successCallback("panels/useStockWrites.ts", "adjust")).toContain("else void invalidate()");
  const archive = "panels/useInventoryArchive.ts";
  for (const mutation of ["archive", "unarchive"]) {
    expect(successCallback(archive, mutation)).toContain("invalidate()");
  }
  expect(source("panels/TrackingConversionDialog.tsx")).toMatch(/const refresh = \(\) => \{\s*invalidateInventoryViews\(/);
  expect(source("panels/BulkImport.tsx")).toMatch(/const refreshInventory = \(\) => \{\s*void invalidateInventoryViews\(/);
  expect(source("panels/BulkImport.tsx")).toMatch(/if \(appliedJobDone !== null\) refreshInventory\(\)/);
  expect(source("panels/QueuesInvalidation.ts")).toMatch(/if \(scope.inventory\) \{\s*(?:void )?invalidateInventoryViews\(/);
  expect(source("panels/machine/ConsumablesTab.tsx")).toContain("onLogged={refresh}");
  expect(source("panels/machine/ConsumablesTab.tsx")).toContain("const refresh = () => invalidateInventoryViews(queryClient)");
  expect(source("panels/LinkedConsumableUse.tsx")).toMatch(/await submitLinkedUse\([\s\S]*?invalidateInventoryViews\(/);
  expect(source("panels/ProblemReportsQueue.tsx")).toContain("onTriaged={refresh}");
  expect(source("panels/ProblemReportsQueue.tsx")).toContain("invalidateInventoryViews(queryClient, makerspace.id, makerspace.slug)");
  expect(source("panels/ProcurementPanel.tsx").match(/onDone=\{\(\) => \{[^}]*invalidateInventoryViews\(/g)).toHaveLength(2);
});

it("invalidates stock screens, including the public catalogue without a slug", async () => {
  const invalidateQueries = vi.fn().mockResolvedValue(undefined);
  await invalidateInventoryViews({ invalidateQueries } as unknown as QueryClient, 12);
  const keys = invalidateQueries.mock.calls.map(([options]) => options.queryKey);
  expect(keys).toEqual(expect.arrayContaining([
    ["dashboard", 12], ["inventory", 12], ["needs-fix-shelf", 12], ["inventory-assets"],
    ["container-contents"], ["lending-history"], ["consumables", 12], ["machine-consumables"],
    ["public-inventory"], ["public-inventory-detail"], ["public-stats"],
  ]));
  invalidateQueries.mockClear();
  await invalidatePublicInventory({ invalidateQueries } as unknown as QueryClient, "forge");
  expect(invalidateQueries).toHaveBeenCalledWith({ queryKey: ["dashboard"] });
});
