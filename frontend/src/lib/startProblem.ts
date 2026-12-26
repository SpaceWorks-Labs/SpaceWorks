/** What a person sees when the app's own files cannot be loaded (offline, or an old page after an update): never a blank page. */
export function startProblem(error: unknown, text: string, reload: string) {
  console.error(error);
  document.getElementById("sw-splash")?.remove();
  const root = document.getElementById("root");
  if (!root) return;
  const box = document.createElement("main");
  box.className = "mx-auto grid min-h-screen max-w-md content-center justify-items-start gap-4 p-4 text-ink";
  const message = document.createElement("p");
  message.setAttribute("role", "alert");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "desk-button-brand";
  button.textContent = reload;
  button.addEventListener("click", () => window.location.reload());
  box.append(message, button);
  root.replaceChildren(box);
  message.textContent = text; // After the node is there, so that it is announced.
}
