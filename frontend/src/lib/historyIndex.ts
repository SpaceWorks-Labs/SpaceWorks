/** The position the router gave the current history entry, if it made one. */
export const historyIndex = () => (window.history.state as { idx?: number } | null)?.idx;
