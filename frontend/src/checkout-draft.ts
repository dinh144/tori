const key = "tori-checkout";

/** What the customer typed, for this tab only; dropped when it belongs to another checkout. */
export function readDraft<T>(checkoutId: string): T | undefined {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) ?? "null") as { checkout_id: string; draft: T } | null;
    if (saved?.checkout_id === checkoutId) return saved.draft;
    clearDraft();
  } catch { /* Storage is off or unreadable: the form starts empty. */ }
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
