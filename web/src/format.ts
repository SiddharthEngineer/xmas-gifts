// Small display helpers shared by the wishlist pages.

/** "$12.50" in the item's currency; null when there is no price. */
export function formatPrice(cents: number | null, currency: string): string | null {
  if (cents === null) return null;
  try {
    return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(cents / 100);
  } catch {
    return `${(cents / 100).toFixed(2)} ${currency}`;
  }
}

/** The store name: the url's host without `www.` (§11 item 2). */
export function storeName(url: string | null): string | null {
  if (!url) return null;
  try {
    return new URL(url).hostname.replace(/^www\./, "") || null;
  } catch {
    return null;
  }
}
