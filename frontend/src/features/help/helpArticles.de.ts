/** The German help articles, in one chunk that only German readers download (`loadHelpLocale`). */
export default import.meta.glob("../../help-content/de/*/*.md", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
