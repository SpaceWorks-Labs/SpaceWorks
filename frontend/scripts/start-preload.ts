import type { Plugin } from "vite";

/** main.tsx imports the app only once the language is active; index.html names the app's files, so they load meanwhile. */
export function startPreload(): Plugin {
  let base = "/";
  return {
    name: "spaceworks-start-preload", apply: "build",
    configResolved(config) { base = config.base; },
    transformIndexHtml: { order: "post", handler(html, { bundle }) {
      if (!bundle) return;
      const chunks = Object.values(bundle).flatMap((item) => item.type === "chunk" ? [item] : []);
      const app = chunks.find((chunk) => chunk.facadeModuleId?.replace(/\\/g, "/").endsWith("/src/startApp.tsx"));
      if (!app) throw new Error("No chunk for src/startApp.tsx.");
      const files = new Set([app.fileName]);
      const styles = new Set<string>();
      for (const file of files) {
        const chunk = chunks.find((item) => item.fileName === file);
        chunk?.imports.forEach((name) => files.add(name));
        chunk?.viteMetadata?.importedCss.forEach((name) => styles.add(name));
      }
      const missing = (names: Set<string>) => [...names].filter((name) => !html.includes(base + name));
      return [
        ...missing(files).map((name) => ({ tag: "link", attrs: { rel: "modulepreload", crossorigin: true, href: base + name }, injectTo: "head" as const })),
        ...missing(styles).map((name) => ({ tag: "link", attrs: { rel: "stylesheet", crossorigin: true, href: base + name }, injectTo: "head" as const })),
      ];
    } },
  };
}
