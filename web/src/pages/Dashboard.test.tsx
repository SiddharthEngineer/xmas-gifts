import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import type { Dashboard, DashboardPerson, Me, ShoppingClaim, ShoppingList } from "../api";

const ME: Me = {
  signed_in: true, email: "ann@example.com", name: "Ann", admin: false,
  profile: { id: 1, name: "Ann", kind: "person", note: null, avatar_url: null, ideas: 0 },
  kids: [{ id: 2, name: "Bo", kind: "kid", note: null, avatar_url: null, ideas: 5 }],
  families: [{ id: 7, name: "Smiths" }, { id: 8, name: "Joneses" }],
  login_url: "/auth/login",
};

function person(id: number, name: string, extra: Partial<DashboardPerson> = {}): DashboardPerson {
  return { profile_id: id, name, avatar_url: null, kind: "person", families: ["Smiths"], ideas: 2,
    status: "not_started", ignored: false, ...extra };
}

const PEOPLE = [
  person(3, "Cat", { status: "claimed" }),
  person(4, "Dan", { status: "delivered", families: ["Joneses"] }),
  person(5, "Eve", { kind: "kid" }),
  person(6, "Fay", { ignored: true }),
];

function claim(id: number, extra: Partial<ShoppingClaim> = {}): ShoppingClaim {
  return { id, giver_name: "Me", mine: true, title: `Gift ${id}`, url: null, image_url: null, price_cents: 1000, custom: false, purchased: false,
    shipped: false, delivered: false, purchased_at: null, shipped_at: null, delivered_at: null, item_removed: false,
    item_edited: false, ...extra };
}

type Handler = (method: string, path: string, body: unknown) => [number, unknown] | undefined;

/** Serve /me, /dashboard and /shopping-list, with `handler` answering first; records "METHOD /path". */
function serve(handler: Handler = () => undefined, shopping?: ShoppingList, me: Me = ME) {
  const calls: string[] = [];
  const dashboard: Dashboard = { season: 2026, people: PEOPLE, done: 1, total: 3 };
  const list: ShoppingList = shopping ?? {
    season: 2026,
    recipients: [{ recipient: { profile_id: 3, name: "Cat" }, claims: [claim(11), claim(12, { custom: true })] }],
    total_cents: 2000,
  };
  vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = String(url).replace("/wishlists/api", "");
    calls.push(`${method} ${path}`);
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const [status, payload] = handler(method, path, body) ??
      (path === "/me" ? [200, me] : path === "/dashboard" ? [200, dashboard] : path === "/shopping-list"
        ? [200, list] : [404, { error: "not_found", message: "Nope." }]);
    return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

async function visit() {
  window.history.pushState({}, "", "/wishlists/");
  render(<App />);
  await screen.findByRole("heading", { name: "Christmas 2026" });
  await screen.findByRole("heading", { name: "Shopping list" });
}

function rowNames(): string[] {
  return screen.getAllByRole("row").slice(1).map((r) => within(r).getAllByRole("link")[0].textContent ?? "");
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("dashboard", () => {
  it("shows the season, progress, my lists and everyone with their status word", async () => {
    serve();
    await visit();
    expect(screen.getByText("1 of 3 done")).toBeTruthy();
    const bar = screen.getByRole("navigation", { name: "My wishlists" });
    const mine = within(bar).getByRole("link", { name: "My wishlist: 0 ideas added" });
    expect(mine.getAttribute("href")).toBe("/wishlists/me");
    expect(within(mine).getByText("0").className).toContain("ideas-none");
    const bo = within(bar).getByRole("link", { name: "Bo's wishlist: 5 ideas added" });
    expect(bo.getAttribute("href")).toBe("/wishlists/p/2/edit");
    expect(within(bo).getByText("5").className).toContain("ideas-some");
    expect(within(bar).queryByRole("link", { name: /add a kid/i })).toBeNull();
    expect(screen.queryByText(/add a kid/i)).toBeNull();
    expect(rowNames()).toEqual(["Cat", "Dan", "Eve", "Fay"]);
    const cat = screen.getAllByRole("row")[1];
    expect(within(cat).getByText("Claimed")).toBeTruthy();
    expect(within(screen.getAllByRole("row")[3]).getByText("kid")).toBeTruthy();
    expect(screen.getAllByRole("row")[4].className).toContain("ignored");
  });

  it("filters by status and by family", async () => {
    serve();
    await visit();
    fireEvent.click(screen.getByRole("button", { name: "In progress" }));
    expect(rowNames()).toEqual(["Cat"]);
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(rowNames()).toEqual(["Dan"]);
    fireEvent.click(screen.getByRole("button", { name: "Not started" }));
    expect(rowNames()).toEqual(["Eve", "Fay"]);
    fireEvent.click(screen.getByRole("button", { name: "All" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Family" }), { target: { value: "Joneses" } });
    expect(rowNames()).toEqual(["Dan"]);
  });

  it("hides the family picker with one family", async () => {
    serve(undefined, undefined, { ...ME, families: [{ id: 7, name: "Smiths" }] });
    await visit();
    expect(screen.queryByRole("combobox", { name: "Family" })).toBeNull();
  });

  it("opens a wishlist on row click, but not when ticking Ignore", async () => {
    const calls = serve((method) => (method === "PUT" ? [200, { ignored: true }] : undefined));
    await visit();
    fireEvent.click(screen.getByRole("checkbox", { name: "Ignore Cat" }));
    expect(window.location.pathname).toBe("/wishlists/");
    await waitFor(() => expect(calls).toContain("PUT /ignores/3"));
    fireEvent.click(screen.getAllByRole("row")[1]);
    expect(window.location.pathname).toBe("/wishlists/p/3");
  });

  it("moves an ignored row last at once and rolls back with a toast on error", async () => {
    let fail = false;
    serve((method) => (method === "PUT" ? (fail ? [500, { error: "x", message: "Oops." }] : [200, {}]) : undefined));
    await visit();
    fireEvent.click(screen.getByRole("checkbox", { name: "Ignore Cat" }));
    expect(rowNames()).toEqual(["Dan", "Eve", "Cat", "Fay"]);
    cleanup();
    fail = true;
    await visit();
    fireEvent.click(screen.getByRole("checkbox", { name: "Ignore Cat" }));
    expect(await screen.findByText("Couldn't update Cat: Oops.")).toBeTruthy();
    expect(rowNames()[0]).toBe("Cat");
  });
});

describe("shopping list", () => {
  it("cascades a tick optimistically, sends it and refetches the dashboard", async () => {
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    const sent: unknown[] = [];
    const calls = serve((method, _path, body) => {
      if (method !== "PATCH") return undefined;
      sent.push(body);
      return [200, claim(11, { purchased: true, shipped: true, delivered: true })];
    });
    await visit();
    const before = calls.filter((c) => c === "GET /dashboard").length;
    const vi_fetch = globalThis.fetch;
    vi.stubGlobal("fetch", vi.fn(async (...args: Parameters<typeof fetch>) => {
      if (args[1]?.method === "PATCH") await gate;
      return vi_fetch(...args);
    }));
    const row = screen.getByText("Gift 11").closest("li")!;
    fireEvent.click(within(row).getByRole("checkbox", { name: "Delivered" }));
    for (const name of ["Purchased", "Shipped", "Delivered"]) {
      expect((within(row).getByRole("checkbox", { name }) as HTMLInputElement).checked).toBe(true);
    }
    expect(within(row).queryByRole("button", { name: "Unclaim" })).toBeNull();
    release();
    await waitFor(() => expect(calls.filter((c) => c === "GET /dashboard").length).toBe(before + 1));
    expect(sent).toEqual([{ delivered: true }]);
    expect(calls).toContain("PATCH /claims/11");
  });

  it("rolls a tick back with a toast on error", async () => {
    serve((method) => (method === "PATCH" ? [409, { error: "x", message: "Nope." }] : undefined));
    await visit();
    const row = screen.getByText("Gift 11").closest("li")!;
    fireEvent.click(within(row).getByRole("checkbox", { name: "Purchased" }));
    expect(await screen.findByText('Couldn\'t update "Gift 11": Nope.')).toBeTruthy();
    expect((within(row).getByRole("checkbox", { name: "Purchased" }) as HTMLInputElement).checked).toBe(false);
  });

  it("tags a household member's claim with their name, and offers it the same actions", async () => {
    serve(undefined, {
      season: 2026,
      recipients: [{ recipient: { profile_id: 3, name: "Cat" }, claims: [
        claim(11), claim(12, { mine: false, giver_name: "Ana" }),
      ] }],
      total_cents: 2000,
    });
    await visit();
    const row = (id: number) => screen.getByText(`Gift ${id}`).closest("li")!;
    expect(within(row(12)).getByText("Ana")).toBeTruthy();
    expect(within(row(12)).getByRole("button", { name: "Unclaim" })).toBeTruthy();
    expect(within(row(11)).queryByText("Me")).toBeNull();
  });

  it("offers Unclaim until purchased and Remove for custom or removed gifts, with tags", async () => {
    serve(undefined, {
      season: 2026,
      recipients: [{ recipient: { profile_id: 3, name: "Cat" }, claims: [
        claim(11), claim(12, { purchased: true }), claim(13, { custom: true, purchased: true }),
        claim(14, { item_removed: true, purchased: true }), claim(15, { item_edited: true }),
      ] }],
      total_cents: 5000,
    });
    await visit();
    const buttons = (id: number) =>
      within(screen.getByText(`Gift ${id}`).closest("li")!).queryAllByRole("button").map((b) => b.textContent);
    expect(buttons(11)).toEqual(["Unclaim"]);
    expect(buttons(12)).toEqual([]);
    expect(buttons(13)).toEqual(["Remove"]);
    expect(buttons(14)).toEqual(["Remove"]);
    expect(screen.getByText("Removed from their list")).toBeTruthy();
    expect(screen.getByText("Edited since you claimed")).toBeTruthy();
    expect(screen.getByText("$50.00")).toBeTruthy();
  });

  it("unclaims, dropping the row and the total", async () => {
    let deleted = false;
    const after: ShoppingList = {
      season: 2026, recipients: [{ recipient: { profile_id: 3, name: "Cat" }, claims: [claim(12, { custom: true })] }],
      total_cents: 1000,
    };
    const calls = serve((method, path) => {
      if (method === "DELETE") {
        deleted = true;
        return [200, { deleted: 11 }];
      }
      return path === "/shopping-list" && deleted ? [200, after] : undefined;
    });
    await visit();
    fireEvent.click(screen.getByRole("button", { name: "Unclaim" }));
    await waitFor(() => expect(screen.queryByText("Gift 11")).toBeNull());
    expect(calls).toContain("DELETE /claims/11");
    expect(screen.getByText("$10.00", { selector: ".shopping-total .price" })).toBeTruthy();
  });

  it("brings an unclaimed row back with a toast when the server refuses", async () => {
    serve((method) => (method === "DELETE" ? [409, { error: "purchased", message: "Already bought." }] : undefined));
    await visit();
    fireEvent.click(screen.getByRole("button", { name: "Unclaim" }));
    expect(screen.queryByText("Gift 11")).toBeNull();
    expect(await screen.findByText('Couldn\'t remove "Gift 11": Already bought.')).toBeTruthy();
    expect(screen.getByText("Gift 11")).toBeTruthy();
  });

  it("adds a gift not on their list", async () => {
    let posted: unknown;
    serve((method, path, body) => {
      if (method === "POST" && path === "/shopping-list") {
        posted = body;
        return [201, claim(20, { custom: true })];
      }
      return undefined;
    });
    await visit();
    fireEvent.click(screen.getByRole("button", { name: "+ Gift not on their list" }));
    fireEvent.change(screen.getByLabelText("Title"), { target: { value: "Socks" } });
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "$12.5" } });
    fireEvent.click(screen.getByRole("button", { name: "Add gift" }));
    await waitFor(() => expect(posted).toEqual({ recipient_profile_id: 3, title: "Socks", url: null, price_cents: 1250 }));
  });
});

describe("families menu", () => {
  it("leaves a family after confirming, then refetches /me, /dashboard and the shopping list", async () => {
    const calls = serve((method) => (method === "DELETE" ? [200, { left: true }] : undefined));
    await visit();
    fireEvent.click(screen.getByText("Families"));
    fireEvent.click(screen.getAllByRole("button", { name: "Leave" })[1]);
    const dialog = screen.getByRole("alertdialog", { name: "Leave Joneses?" });
    const counts = () => ["GET /me", "GET /dashboard", "GET /shopping-list"].map((c) => calls.filter((x) => x === c).length);
    const before = counts();
    fireEvent.click(within(dialog).getByRole("button", { name: "Leave" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(calls).toContain("DELETE /families/8/membership");
    await waitFor(() => expect(counts()).toEqual(before.map((n) => n + 1)));
  });

  it("shows everyone again after leaving the family being filtered on", async () => {
    let left = false;
    const one: Me = { ...ME, families: [{ id: 7, name: "Smiths" }] };
    serve((method, path) => {
      if (method === "DELETE") {
        left = true;
        return [200, { left: true }];
      }
      return path === "/me" && left ? [200, one] : undefined;
    });
    await visit();
    fireEvent.change(screen.getByRole("combobox", { name: "Family" }), { target: { value: "Joneses" } });
    expect(rowNames()).toEqual(["Dan"]);
    fireEvent.click(screen.getByText("Families"));
    fireEvent.click(screen.getAllByRole("button", { name: "Leave" })[1]);
    fireEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "Leave" }));
    await waitFor(() => expect(screen.queryByRole("combobox", { name: "Family" })).toBeNull());
    expect(rowNames()).toEqual(["Cat", "Dan", "Eve", "Fay"]);
  });
});
