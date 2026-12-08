import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import type { Me } from "./api";

const SIGNED_OUT: Me = {
  signed_in: false, email: null, name: null, admin: false, profile: null, kids: [], families: [],
  login_url: "/auth/login?next=%2Fwishlists%2F",
};
const NO_FAMILY: Me = {
  ...SIGNED_OUT, signed_in: true, email: "ann@example.com", name: "Ann",
  profile: { id: 1, name: "Ann", kind: "person", note: null, avatar_url: null },
};
const IN_FAMILY: Me = { ...NO_FAMILY, families: [{ id: 7, name: "Smiths" }] };

type Route = (method: string, path: string) => [number, unknown];

const DASHBOARD = { season: 2026, people: [], done: 0, total: 0 };
const SHOPPING = { season: 2026, recipients: [], total_cents: 0 };

/** Answer fetches from `route` (an empty dashboard and shopping list by default), recording each call as
 * "METHOD /path". */
function serve(route: Route) {
  const calls: string[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    const path = String(url).replace("/wishlists/api", "");
    calls.push(`${method} ${path}`);
    const [status, body] =
      path === "/dashboard" ? [200, DASHBOARD] : path === "/shopping-list" ? [200, SHOPPING] : route(method, path);
    return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
  }));
  return calls;
}

function visit(path: string) {
  window.history.pushState({}, "", `/wishlists${path}`);
  render(<App />);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("gate", () => {
  it("shows sign-in with next set to the current path when signed out", async () => {
    serve(() => [200, SIGNED_OUT]);
    visit("/p/3?sort=price");
    const link = await screen.findByRole("link", { name: "Sign in with Google" });
    expect(link.getAttribute("href")).toBe("/auth/login?next=%2Fwishlists%2Fp%2F3%3Fsort%3Dprice");
  });

  it("shows the no-family message to someone with no family and no kids", async () => {
    serve(() => [200, NO_FAMILY]);
    visit("/");
    expect(await screen.findByText(/not in a wishlist family yet/)).toBeTruthy();
  });

  it("lets a kid's manager in without a family", async () => {
    serve(() => [200, { ...NO_FAMILY, kids: [{ id: 2, name: "Bo", kind: "kid", note: null, avatar_url: null }] }]);
    visit("/");
    expect(await screen.findByRole("heading", { name: "Christmas 2026" })).toBeTruthy();
  });

  it("lets an admin with no family reach /admin but not the dashboard", async () => {
    serve((_m, path) => (path === "/me" ? [200, { ...NO_FAMILY, admin: true }] : [200, { families: [] }]));
    visit("/admin");
    expect(await screen.findByRole("heading", { name: "Families" })).toBeTruthy();
    cleanup();
    visit("/");
    expect(await screen.findByText(/not in a wishlist family yet/)).toBeTruthy();
  });

  it("shows No access without Retry when the site refuses /me", async () => {
    serve(() => [403, { error: "forbidden" }]);
    visit("/");
    expect(await screen.findByRole("heading", { name: "No access" })).toBeTruthy();
    expect(screen.getByText("You don't have access to Xmas Wishlists. Ask an admin.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
    expect(screen.queryByText(/Something went wrong/)).toBeNull();
  });

  it("shows sign-in when /me says sign-in is required", async () => {
    serve(() => [401, { error: "sign_in_required" }]);
    visit("/p/3");
    const link = await screen.findByRole("link", { name: "Sign in with Google" });
    expect(link.getAttribute("href")).toBe("/auth/login?next=%2Fwishlists%2Fp%2F3");
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("keeps Retry for a server error on /me", async () => {
    serve(() => [500, { error: "internal" }]);
    visit("/");
    expect(await screen.findByRole("button", { name: "Retry" })).toBeTruthy();
    expect(screen.queryByText("No access")).toBeNull();
  });

  it("shows an error with Retry when /me fails, and recovers", async () => {
    let fail = true;
    serve(() => (fail ? [502, { error: "bad_gateway", message: "Down for a moment." }] : [200, IN_FAMILY]));
    visit("/");
    expect(await screen.findByText("Down for a moment.")).toBeTruthy();
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { name: "Christmas 2026" })).toBeTruthy();
  });
});

describe("join page", () => {
  const info = { family: { name: "Smiths", members: ["Ann", "Bob"] }, member: false };

  it("asks a signed-out visitor to sign in, coming back to the join page", async () => {
    serve((_m, path) => (path === "/me" ? [200, SIGNED_OUT] : [200, info]));
    visit("/join/tok1");
    const link = await screen.findByRole("link", { name: "Sign in with Google to join Smiths" });
    expect(link.getAttribute("href")).toBe("/auth/login?next=%2Fwishlists%2Fjoin%2Ftok1");
  });

  it("says a dead link isn't active", async () => {
    serve((_m, path) => (path === "/me" ? [200, NO_FAMILY] : [404, { error: "not_found", message: "x" }]));
    visit("/join/gone");
    expect(await screen.findByText("This invite link isn't active. Ask Siddharth for a new one.")).toBeTruthy();
  });

  it("joins, reloads /me and goes to the dashboard", async () => {
    let joined = false;
    const calls = serve((method, path) => {
      if (path === "/me") return [200, joined ? IN_FAMILY : NO_FAMILY];
      if (method === "POST") {
        joined = true;
        return [200, { family: { id: 7, name: "Smiths" }, member: true, joined: true }];
      }
      return [200, info];
    });
    visit("/join/tok1");
    expect(await screen.findByText("2 members so far.")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Join" }));
    expect(await screen.findByRole("heading", { name: "Christmas 2026" })).toBeTruthy();
    expect(window.location.pathname).toMatch(/^\/wishlists\/?$/);
    expect(calls).toContain("POST /join/tok1");
    expect(calls.filter((c) => c === "GET /me")).toHaveLength(2);
  });

  it("sends an existing member straight to the dashboard", async () => {
    serve((_m, path) => (path === "/me" ? [200, IN_FAMILY] : [200, { ...info, member: true }]));
    visit("/join/tok1");
    expect(await screen.findByRole("heading", { name: "Christmas 2026" })).toBeTruthy();
  });
});

describe("admin", () => {
  const ADMIN: Me = { ...IN_FAMILY, admin: true };
  const FAMILY = {
    id: 1, name: "Smiths", slug: "smiths", created_at: "2026-11-01T00:00:00Z", archived_at: null, member_count: 2,
    invite_url: "/wishlists/join/tok1", invite_enabled: true,
    members: [
      { email: "ann@example.com", name: "Ann", source: "admin", joined_at: "2026-11-01T00:00:00Z", signed_in: true },
      { email: "bob@example.com", name: null, source: "admin", joined_at: "2026-11-02T00:00:00Z", signed_in: false },
    ],
    kids: [{ id: 5, name: "Bo", parents: ["ann@example.com"] }],
  };
  const KIDS = {
    kids: [{ id: 5, name: "Bo", avatar_url: null, families: ["Smiths"],
             parents: [{ email: "ann@example.com", name: "Ann", signed_in: true }] }],
  };
  const NUCLEAR_VIEW = { family_id: 1, archived: false, nuclear_families: [], unlinked: [] };

  /** The family dashboard's reads: the family, every kid, and its households. */
  function dashboardRead(path: string): unknown {
    if (path === "/admin/kids") return KIDS;
    if (path === "/admin/nuclear-families?family_id=1") return NUCLEAR_VIEW;
    if (path === "/admin/nuclear-families") return [];
    return FAMILY;
  }

  it("shows Page not found on /admin to a non-admin, and no Admin link on the dashboard", async () => {
    const calls = serve(() => [200, IN_FAMILY]);
    visit("/admin/overview");
    expect(await screen.findByRole("heading", { name: "Page not found" })).toBeTruthy();
    expect(calls.some((c) => c.includes("/admin"))).toBe(false);
    cleanup();
    visit("/");
    expect(await screen.findByRole("heading", { name: "Christmas 2026" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Admin" })).toBeNull();
  });

  it("shows the Admin link on the dashboard to the admin", async () => {
    serve(() => [200, ADMIN]);
    visit("/");
    expect(await screen.findByRole("link", { name: "Admin" })).toBeTruthy();
  });

  it("lists members, kids through parents and the invite link", async () => {
    serve((_m, path) => (path === "/me" ? [200, ADMIN] : [200, dashboardRead(path)]));
    visit("/admin/families/1");
    expect(await screen.findByText("not signed in yet")).toBeTruthy();
    const parents = await screen.findByRole("list", { name: "Bo's parents" });
    expect(parents.textContent).toContain("Ann · ann@example.com");
    const link = screen.getByRole("textbox", { name: "Invite link" }) as HTMLInputElement;
    expect(link.value).toBe(`${window.location.origin}/wishlists/join/tok1`);
  });

  it("adds people by email and shows added, skipped and invalid", async () => {
    let sent: unknown = null;
    vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
      const path = String(url).replace("/wishlists/api", "");
      if (init?.method === "POST") sent = JSON.parse(String(init.body));
      const body = path === "/me" ? ADMIN : init?.method === "POST"
        ? { added: ["cy@example.com"], skipped: ["ann@example.com"], invalid: ["nope"] } : dashboardRead(path);
      return new Response(JSON.stringify(body), { status: 200 });
    }));
    visit("/admin/families/1");
    fireEvent.change(await screen.findByRole("textbox", { name: "Add by email" }), {
      target: { value: "cy@example.com,\nann@example.com, nope" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByText("Added: cy@example.com")).toBeTruthy();
    expect(screen.getByText("Skipped (already members): ann@example.com")).toBeTruthy();
    expect(screen.getByText("Invalid: nope")).toBeTruthy();
    expect(sent).toEqual({ emails: ["cy@example.com", "ann@example.com", "nope"] });
  });

  it("confirms before rotating the invite link", async () => {
    const calls = serve((method, path) =>
      path === "/me" ? [200, ADMIN]
        : method === "POST" ? [200, { invite_url: "/wishlists/join/tok2", invite_enabled: true }]
          : [200, dashboardRead(path)]);
    visit("/admin/families/1");
    fireEvent.click(await screen.findByRole("button", { name: "Rotate" }));
    expect(screen.getByText("The old link stops working.")).toBeTruthy();
    expect(calls).not.toContain("POST /admin/families/1/invite");
    fireEvent.click(screen.getAllByRole("button", { name: "Rotate" })[1]);
    await screen.findByDisplayValue(`${window.location.origin}/wishlists/join/tok2`);
    expect(calls).toContain("POST /admin/families/1/invite");
  });

  it("sorts the overview with zero-idea people first", async () => {
    const overview = { season: 2026, profiles: [
      { id: 1, name: "Ann", kind: "person", families: ["Smiths"], item_count: 3 },
      { id: 2, name: "Zed", kind: "person", families: ["Smiths"], item_count: 0 },
      { id: 3, name: "Bo", kind: "kid", families: [], item_count: 0 },
    ] };
    serve((_m, path) => (path === "/me" ? [200, ADMIN] : [200, overview]));
    visit("/admin/overview");
    await screen.findByRole("heading", { name: "Overview 2026" });
    const names = screen.getAllByRole("row").slice(1).map((r) => r.querySelector("td")?.textContent);
    expect(names).toEqual(["Bo", "Zed", "Ann"]);
  });
});
