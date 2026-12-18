export function readStorage(key: string, fallback = "") {
  try {
    return window.localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

export function writeStorage(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Storage can be unavailable in private or locked-down browser contexts.
  }
}

export function removeStorage(key: string) {
  try {
    window.localStorage.removeItem(key);
  } catch {
    // Storage can be unavailable in private or locked-down browser contexts.
  }
}

export function readSession(key: string) {
  try { return window.sessionStorage.getItem(key); } catch { return null; }
}

export function writeSession(key: string, value: string) {
  try { window.sessionStorage.setItem(key, value); return true; } catch { return false; }
}

export function removeSession(key: string) {
  try { window.sessionStorage.removeItem(key); } catch { /* Storage may be disabled. */ }
}
