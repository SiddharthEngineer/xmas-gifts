import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type { GiverItem, Me, OwnerItem, ProfileView } from "../api";
import { sortItems } from "./Wishlist";

const ME: Me = {
  signed_in: true, email: "ann@example.com", name: "Ann", admin: false,
  profile: { id: 1, name: "Ann", kind: "person", note: null, avatar_url: null },
  kids: [{ id: 2, name: "Bo", kind: "kid", note: null, avatar_url: null }],
  families: [{ id: 7, name: "Smiths" }],
  login_url: "/auth/login",
};

function owner(id: number, extra: Partial<OwnerItem> = {}): OwnerItem {
  return { id, title: `Gift ${id}`, description: null, url: null, price_cents: 1000 * id, currency: "USD",
    image_url: null, quantity: 1, most_wanted: false, position: id, edited_at: null, ...extra };
}

function giver(id: number, extra: Partial<GiverItem> = {}): GiverItem {
  return { ...owner(id), claimed: false, claimed_by_me: false, claimed_by: null, ...extra };
}

type Handler = (method: string, path: string, body: unknown) => [number, unknown] | undefined;

function serve(handler: Handler) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = String(url).replace("/wishlists/api", "");
    calls.push(`${method} ${path}`);
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const [status, payload] = handler(method, path, body) ??
      (path === "/me" ? [200, ME] : [404, { error: "not_found", message: "Nope." }]);
    return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

function visit(path: string) {
  window.history.pushState({}, "", `/wishlists${path}`);
  render(<App />);
}

function titles(): string[] {
  return screen.getAllByRole("article").map((a) => a.getAttribute("aria-label") ?? "");
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("sortItems", () => {
  it("puts claimed after unclaimed whatever the sort", () => {
    const items = [giver(1, { claimed: true, most_wanted: true }), giver(2), giver(3, { most_wanted: true }),
      giver(4, { price_cents: null })];
    expect(sortItems(items, "most_wanted").map((i) => i.id)).toEqual([3, 2, 4, 1]);
    expect(sortItems(items, "price").map((i) => i.id)).toEqual([2, 3, 4, 1]);
    expect(sortItems(items, "newest").map((i) => i.id)).toEqual([4, 3, 2, 1]);
  });
});

describe("wishlist page", () => {
  const CAT: ProfileView = {
    profile: { id: 3, name: "Cat", kind: "person", note: "Size M", avatar_url: null },
    can_edit: false,
    items: [giver(1), giver(2, { claimed: true })],
  };

  it("shows the person and their gifts; a lost race rolls back with a toast", async () => {
    const calls = serve((method, path) => {
      if (path === "/profiles/3") return [200, CAT];
      if (method === "POST" && path === "/items/1/claim")
        return [409, { error: "already_claimed", message: "Someone has already claimed this." }];
      return undefined;
    });
    visit("/p/3");
    await screen.findByRole("heading", { name: "Cat" });
    expect(screen.getByText("Size M")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Edit list" })).toBeNull();
    expect(titles()).toEqual(["Gift 1", "Gift 2"]);
    fireEvent.click(within(screen.getByRole("article", { name: "Gift 1" })).getByRole("button", { name: "Claim" }));
    await screen.findByText("Someone just claimed this");
    expect(within(screen.getByRole("article", { name: "Gift 1" })).getByText("Claimed")).toBeTruthy();
    expect(calls).toContain("POST /items/1/claim");
  });

  it("claims optimistically and offers Unclaim", async () => {
    serve((method, path) => {
      if (path === "/profiles/3") return [200, CAT];
      if (method === "POST" && path === "/items/1/claim")
        return [201, { claim_id: 5, item: giver(1, { claimed: true, claimed_by_me: true }) }];
      return undefined;
    });
    visit("/p/3");
    const card = await screen.findByRole("article", { name: "Gift 1" });
    fireEvent.click(within(card).getByRole("button", { name: "Claim" }));
    await within(screen.getByRole("article", { name: "Gift 1" })).findByRole("button", { name: "Unclaim" });
    expect(screen.getByText("Claimed by you")).toBeTruthy();
  });

  it("shows Edit list for a kid I manage, and a friendly 404", async () => {
    serve((_m, path) => path === "/profiles/2"
      ? [200, { ...CAT, profile: { ...CAT.profile, id: 2, name: "Bo", kind: "kid" }, can_edit: true }]
      : undefined);
    visit("/p/2");
    expect((await screen.findByRole("link", { name: "Edit list" })).getAttribute("href")).toBe("/wishlists/p/2/edit");
    cleanup();
    visit("/p/99");
    await screen.findByRole("heading", { name: "List not found" });
  });

  it("puts Return to Dashboard before the heading", async () => {
    serve((_m, path) => (path === "/profiles/3" ? [200, CAT] : undefined));
    visit("/p/3");
    const heading = await screen.findByRole("heading", { level: 1, name: "Cat" });
    const back = screen.getByRole("link", { name: "← Return to Dashboard" });
    expect(back.getAttribute("href")).toBe("/wishlists");
    expect(back.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });
});

describe("editor", () => {
  const MINE: ProfileView<OwnerItem> = {
    profile: { id: 1, name: "Ann", kind: "person", note: null, avatar_url: null },
    can_edit: true,
    // Even if claim fields ever slipped through, the editor must not show them.
    items: [owner(1), { ...owner(2), claimed: true, claimed_by_me: false } as OwnerItem],
  };

  it("loads the owner view and never shows claims", async () => {
    const calls = serve((_m, path) => (path === "/profiles/1?view=owner" ? [200, MINE] : undefined));
    visit("/me");
    await screen.findByRole("heading", { name: "My wishlist" });
    expect(titles()).toEqual(["Gift 1", "Gift 2"]);
    expect(screen.queryByText(/claim/i)).toBeNull();
    expect(calls).toContain("GET /profiles/1?view=owner");
    // The profile itself only ever in the owner view; /review (§8) lists owner items too.
    expect(calls.some((c) => /^GET \/profiles\/1(\?|$)/.test(c) && !c.includes("view=owner"))).toBe(false);
    expect(calls).toContain("GET /profiles/1/review");
  });

  it("starts with the back link and has no giver preview", async () => {
    serve((_m, path) => (path === "/profiles/1?view=owner" ? [200, MINE] : undefined));
    visit("/me");
    await screen.findByRole("heading", { name: "My wishlist" });
    expect(screen.getByRole("link", { name: "← Return to Dashboard" }).getAttribute("href")).toBe("/wishlists");
    expect(screen.queryByText(/view as giver/i)).toBeNull();
  });

  it("adds a gift through the sheet and deletes one after confirming", async () => {
    const calls = serve((method, path, body) => {
      if (path === "/profiles/2?view=owner")
        return [200, { ...MINE, profile: { ...MINE.profile, id: 2, name: "Bo", kind: "kid" }, items: [owner(1)] }];
      if (method === "POST" && path === "/profiles/2/items") return [201, { ...owner(7), ...(body as object) }];
      if (method === "DELETE" && path === "/items/1") return [200, { deleted: 1 }];
      return undefined;
    });
    visit("/p/2/edit");
    await screen.findByRole("heading", { name: "Bo's wishlist" });
    fireEvent.click(screen.getByRole("button", { name: /Add a gift/ }));
    const sheet = screen.getByRole("dialog");
    fireEvent.change(within(sheet).getByLabelText(/Title/), { target: { value: "Kite" } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Save" }));
    await screen.findByRole("article", { name: "Kite" });
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(within(screen.getByRole("article", { name: "Gift 1" })).getByRole("button", { name: "Delete" }));
    const confirm = screen.getByRole("alertdialog");
    fireEvent.click(within(confirm).getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(screen.queryByRole("article", { name: "Gift 1" })).toBeNull());
    expect(calls).toContain("DELETE /items/1");
  });
});
