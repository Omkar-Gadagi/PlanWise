// The API key of the signed-in user, kept for this browser tab only.
//
// sessionStorage (not localStorage): it disappears when the tab closes and other tabs do not
// see it. Any script running on this page could read it, which is why nginx sends a strict
// Content-Security-Policy: only our own script files may run.

const STORAGE_KEY = "planwise.apiKey";

export function loadApiKey(): string | null {
  try {
    return sessionStorage.getItem(STORAGE_KEY);
  } catch {
    return null; // storage blocked by the browser
  }
}

let apiKey: string | null = loadApiKey();

export function getApiKey(): string | null {
  return apiKey;
}

export function setApiKey(key: string | null): void {
  apiKey = key;
  try {
    if (key) sessionStorage.setItem(STORAGE_KEY, key);
    else sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Storage blocked: the key still works until the page is reloaded.
  }
}
