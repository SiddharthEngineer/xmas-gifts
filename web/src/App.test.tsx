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
    serve(() => [200, { ...NO_FAMILY, admin: true }]);
    visit("/admin/families/1");
    expect(await screen.findByRole("heading", { name: "Admin" })).toBeTruthy();
    cleanup();
    visit("/");
    expect(await screen.findByText(/not in a wishlist family yet/)).toBeTruthy();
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
