import type { AreaRegistry } from "./types";

export const registry: AreaRegistry = {
  area: "site",
  owner: "CONDITIONS-ALL",
  owns: [
    "features/legal/LegalPagesEditor.tsx",
    "features/publicPages/pageApi.ts",
    "features/publicPages/PageHandleForm.tsx",
    "features/showcase/api.ts",
    "features/showcase/noticesApi.ts",
    "features/spaceDisplay/AnthiasSettings.tsx",
    "features/spaceDisplay/DisplayRow.tsx",
    "features/spaceDisplay/DisplaysSettings.tsx",
    "features/spaceDisplay/PublicPageSettings.tsx",
    "features/stats/settings/api.ts",
  ],
  pendingCeiling: 0,
  flows: {
    "features/legal/LegalPagesEditor.tsx": {
      flow: "Edit published privacy or terms text, or reset the operator override.",
      states: {
        "clearing, confirmation and cancel": ["features/legal/__conditions__/LegalPagesEditor.conditions.test.tsx > confirms before clearing a space override and keeps the public page on the platform text"],
        "write, pending and public cache": ["features/legal/__conditions__/LegalPagesEditor.conditions.test.tsx > saves legal text once and refreshes both the editor and public privacy query"],
        "space writes its own text": ["features/legal/LegalPage.test.tsx > lets a space save its own text and clear it back to the platform's"],
        "reset confirmation, cancel and cache": ["features/legal/__conditions__/LegalPagesEditor.conditions.test.tsx > discloses and cancels legal reset before any DELETE"],
        "inline markdown validation": ["features/legal/__conditions__/LegalPagesEditor.conditions.test.tsx > associates a server markdown validation message with the editor"],
        "permission, missing, module off and outage": ["features/legal/__conditions__/LegalPagesEditor.conditions.test.tsx > shows a legal page load state %s %s and enables Retry only for the outage"],
        "version conflict": ["features/legal/__conditions__/LegalPagesEditor.conditions.test.tsx > returns to the default only over the text that was shown, and saves the language that was shown (screens-04-r5 F2)"],
      },
    },
    "features/publicPages/pageApi.ts": {
      flow: "Save, preview, publish and manage a page’s handle and assets.",
      states: {
        "versioned writes and dependent caches": ["features/publicPages/__conditions__/pageApi.conditions.test.tsx > sends the versioned page operation %j and refreshes its dependent queries"],
        "preview and multipart upload": ["features/publicPages/__conditions__/pageApi.conditions.test.tsx > previews without changing the editor cache and uploads an asset with its alt text and version"],
        "version conflict keeps local edits and reloads": ["features/publicPages/PublicPageBuilder.test.tsx > a stale_version rejection raises the conflict alert and refetches"],
        "typed refusal, version, permission and outage propagation": ["features/publicPages/__conditions__/pageApi.conditions.test.tsx > keeps the rejected page operation %s %s out of the cache"],
        "write pending": ["features/publicPages/PublicPageBuilder.test.tsx > shows Saving draft… while the save is in flight"],
        "actor lacks capability": ["features/publicPages/PublicPageBuilder.test.tsx > disables publish and edit for a viewer without the publish/edit capabilities"],
        "published and unpublished": ["features/publicPages/PublicPageBuilder.test.tsx > publishes the saved draft revision and says so", "features/publicPages/PublicPageBuilder.test.tsx > unpublishes and keeps the draft"],
        "unpublish confirmation, cancel and draft retention": ["features/publicPages/__conditions__/PageDestructiveActions.conditions.test.tsx > confirms unpublication, cancels without a write and keeps the draft after publishing is removed"],
        "image deletion confirmation, cancel and pending guard": ["features/publicPages/__conditions__/PageDestructiveActions.conditions.test.tsx > confirms permanent image deletion, cancels without a write and deletes only the selected unpinned image"],
        "image deletion refused while referenced": ["features/publicPages/__conditions__/PageDestructiveActions.conditions.test.tsx > keeps an image when the server refuses deletion with 409 asset_referenced"],
      },
    },
    "features/publicPages/PageHandleForm.tsx": {
      flow: "Check a public handle and claim, rename or release it.",
      states: {
        "claim normalization": ["features/publicPages/PageEditorPanels.test.tsx > lowercases the typed handle, validates the pattern, and claims with the lowercased value"],
        "unclaimed and disabled": ["features/publicPages/PageEditorPanels.test.tsx > says Not claimed and offers claim, with no release button", "features/publicPages/PageEditorPanels.test.tsx > does not submit while disabled"],
        "pending availability and unchanged cache": ["features/publicPages/__conditions__/PageHandleForm.conditions.test.tsx > holds a pending availability check to one uncached read without changing the editor cache"],
        "taken and edited handle": ["features/publicPages/PageEditorPanels.test.tsx > says unavailable for a taken handle and shows a typed error when the check fails", "features/publicPages/PageEditorPanels.test.tsx > checks availability against the owner's endpoint and shows the answer, clearing it when the handle changes"],
        "release and unpublish confirmation": ["features/publicPages/__conditions__/PageHandleForm.conditions.test.tsx > requires confirmation to release and unpublish and Cancel sends no request"],
        "concealed, permission and outage": ["features/publicPages/__conditions__/PageHandleForm.conditions.test.tsx > reports handle check failure %s %s without losing the draft"],
        "versioned release": ["features/publicPages/PageEditorPanels.test.tsx > describes a claimed handle and offers rename and release; release is passed up with the version"],
      },
    },
    "features/showcase/api.ts": {
      flow: "Edit a project and its assets or teammates, or moderate showcase entries.",
      states: {
        "project write and profile cache": ["features/showcase/__conditions__/ShowcaseMutationHooks.conditions.test.tsx > normalizes a project draft and refreshes both project and profile queries"],
        "publication and permissions": ["features/showcase/MyProjects.test.tsx > publishes a draft through PATCH", "features/showcase/MyProjects.test.tsx > gives a teammate Leave instead of delete and team management"],
        "teammate changes": ["features/showcase/MyProjects.test.tsx > lets the owner add and remove a teammate"],
        "upload, image removal and delete": ["features/showcase/MyProjects.test.tsx > uploads a banner and a captioned gallery image through the member presign", "features/showcase/MyProjects.test.tsx > removes a gallery image and the owner can delete after confirming"],
        "moderation payload, restore and cache": ["features/showcase/__conditions__/ShowcaseMutationHooks.conditions.test.tsx > hides a project with its reason and restores it through staff, refreshing only that space", "features/showcase/SpaceShowcase.test.tsx > hides a skill with a reason and restores a hidden one"],
        "moderation authorization, concealment and outage": ["features/showcase/__conditions__/ShowcaseMutationHooks.conditions.test.tsx > preserves the rejected moderation action %s %s without invalidation"],
        "version conflict": { na: "These requests carry no client-supplied version." },
      },
    },
    "features/showcase/noticesApi.ts": {
      flow: "Dismiss project notices, respond to invitations and unblock a project owner.",
      states: {
        "successful actions and badge, notice and project caches": ["features/showcase/__conditions__/ShowcaseMutationHooks.conditions.test.tsx > routes project notice actions and invalidates the owner notices, nav badge and projects"],
        "guardian consent": ["features/showcase/ProjectNotices.test.tsx > accepts a minor's invitation and shows the guardian-consent refusal"],
        "decline and leave effects": ["features/showcase/ProjectNotices.test.tsx > declining an invitation warns about the block and calls DELETE", "features/showcase/ProjectNotices.test.tsx > explains the block before leaving, then leaves as yourself"],
        "concealed invitation": ["features/showcase/__conditions__/ShowcaseMutationHooks.conditions.test.tsx > returns a concealed notice refusal without invalidating the recipient or badge"],
        "version conflict": { na: "These requests carry no client-supplied version." },
        "field validation": { na: "There are no editable text fields in this action." },
      },
    },
    "features/spaceDisplay/AnthiasSettings.tsx": {
      flow: "Add a player, test or sync it, and remove it with confirmation.",
      states: {
        "add, masked write-only password and cache": ["features/spaceDisplay/__conditions__/AnthiasSettings.conditions.test.tsx > keeps the old password out of the form and masks and clears the new password after adding"],
        "test outcome, sync, removal confirmation and cancel": ["features/spaceDisplay/__conditions__/AnthiasSettings.conditions.test.tsx > shows the player test outcome, syncs and confirms removal before deleting"],
        "feature off, concealed miss, capacity and outage": ["features/spaceDisplay/__conditions__/AnthiasSettings.conditions.test.tsx > shows Anthias refusal or outage %s %s without changing the cache"],
        "version conflict": { na: "These requests carry no client-supplied version." },
      },
    },
    "features/spaceDisplay/DisplayRow.tsx": {
      flow: "Save a screen’s configuration and player assignments, rotate its link, or unpair it.",
      states: {
        "concealed, feature off and outage keep the draft": ["features/spaceDisplay/__conditions__/DisplayWrites.conditions.test.tsx > keeps an edited screen draft after %s %s"],
        "edit configuration and assigned players": ["features/spaceDisplay/__conditions__/DisplayWrites.conditions.test.tsx > updates a screen and its players with separate requests"],
        "unpair and link rotation confirmation": ["features/spaceDisplay/__conditions__/DisplayWrites.conditions.test.tsx > cancels screen unpairing and confirms both link rotation and unpairing"],
        "version conflict": { na: "These requests carry no client-supplied version." },
      },
    },
    "features/spaceDisplay/DisplaysSettings.tsx": {
      flow: "Pair a physical screen or provision a screen link.",
      states: {
        "claim, prerequisite, pending and dependent caches": ["features/spaceDisplay/__conditions__/DisplayWrites.conditions.test.tsx > pairs a typed code, guards the pending write and refreshes the screen and player lists"],
        "provision and one-time link": ["features/spaceDisplay/__conditions__/DisplayWrites.conditions.test.tsx > provisions a link without posting a pairing code and reveals only the newly issued address"],
        "expired code, concealed miss, feature off, permission and outage": ["features/spaceDisplay/__conditions__/DisplayWrites.conditions.test.tsx > retains the pairing code on %s %s and offers Retry for the outage"],
        "destructive edit": { na: "This action leaves the underlying records in place." },
        "version conflict": { na: "These requests carry no client-supplied version." },
      },
    },
    "features/spaceDisplay/PublicPageSettings.tsx": {
      flow: "Configure the public Now page’s sections, privacy and refresh interval.",
      states: {
        "permission, concealment and outage retain the form": ["features/spaceDisplay/__conditions__/DisplayWrites.conditions.test.tsx > shows Now settings refusal or outage %s %s without resetting the form"],
        "save and reload, and refresh interval field error": ["features/spaceDisplay/__conditions__/DisplayWrites.conditions.test.tsx > refreshes the public page settings after saving and places a refused interval on its field"],
        "destructive edit": { na: "This action leaves the underlying records in place." },
        "version conflict": { na: "These requests carry no client-supplied version." },
      },
    },
    "features/stats/settings/api.ts": {
      flow: "Save public statistics settings, including visibility that the staff role may change.",
      states: {
        "exact patch, response cache and dependent readers": ["features/stats/settings/__conditions__/api.conditions.test.tsx > patches only the selected settings, adopts the response and refreshes stats readers"],
        "area manager controls and operator locks": ["features/stats/settings/PublicStatsSettingsPanel.test.tsx > lets an Inventory Manager change only their area without sending global settings", "features/stats/settings/PublicStatsSettingsPanel.test.tsx > honours effective Space Manager overrides while retaining the lock explanation"],
        "read-only controls": ["features/stats/settings/PublicStatsSettingsPanel.test.tsx > is read-only for anyone but the Space Manager and links the previews"],
        "section reordering and headline cap": ["features/stats/settings/PublicStatsSettingsPanel.test.tsx > reorders and toggles sections, then saves only changed page settings", "features/stats/settings/PublicStatsSettingsPanel.test.tsx > caps the headline at the maximum, in tick order"],
        "permission, concealed miss, validation and outage propagation": ["features/stats/settings/__conditions__/api.conditions.test.tsx > retains the saved stats settings on %s %s"],
        "destructive edit": { na: "This action leaves the underlying records in place." },
        "version conflict": { na: "These requests carry no client-supplied version." },
      },
    },
  },
};
