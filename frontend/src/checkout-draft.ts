const key = "tori-checkout";

/** The draft of this tab, whichever checkout it belongs to. */
export function savedDraft<T>(): { checkout_id: string; draft: T } | undefined {
  try {
    return JSON.parse(sessionStorage.getItem(key) ?? "null") ?? undefined;
  } catch { /* Storage is off or unreadable: the form starts empty. */ }
}

/** What the customer typed, for this tab only; dropped when it belongs to another checkout. */
export function readDraft<T>(checkoutId: string): T | undefined {
  const saved = savedDraft<T>();
  if (saved?.checkout_id === checkoutId) return saved.draft;
  clearDraft();
}

export function writeDraft(checkoutId: string, draft: unknown) {
  try {
    sessionStorage.setItem(key, JSON.stringify({ checkout_id: checkoutId, draft }));
  } catch { /* Storage is off or full: the form works without a saved copy. */ }
}

export function clearDraft() {
  try {
    sessionStorage.removeItem(key);
  } catch { /* Nothing was saved. */ }
}
