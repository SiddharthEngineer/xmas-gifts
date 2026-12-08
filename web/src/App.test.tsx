import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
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
    serve((_m, path) => (path === "/me" ? [200, { ...NO_FAMILY, admin: true }]
      : path === "/admin/overview" ? [200, { season: 2026, profiles: [] }] : [200, { families: [] }]));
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
  /** The family dashboard's reads: the family and every kid. */
  function dashboardRead(path: string): unknown {
    if (path === "/admin/kids") return KIDS;
    return FAMILY;
  }

  /** /admin's reads besides /me: families, households, people and the overview. */
  function adminRead(path: string, overview: unknown = { season: 2026, profiles: [] }): [number, unknown] {
    if (path === "/admin/overview") return [200, overview];
    if (path === "/admin/nuclear-families") return [200, []];
    if (path === "/admin/people") return [200, { people: [] }];
    return [200, { families: [FAMILY] }];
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

  it("lists members and the invite link, with nuclear families left to /admin", async () => {
    const calls = serve((_m, path) => (path === "/me" ? [200, ADMIN] : [200, dashboardRead(path)]));
    visit("/admin/families/1");
    expect(await screen.findByText("not signed in yet")).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Nuclear families" })).toBeNull();
    expect(calls.some((c) => c.includes("nuclear"))).toBe(false);
    const link = screen.getByRole("textbox", { name: "Invite link" }) as HTMLInputElement;
    expect(link.value).toBe(`${window.location.origin}/wishlists/join/tok1`);
  });

  /** Serve the family dashboard, answering each POST to the members API from `answers` in turn; returns the bodies. */
  function serveMembers(answers: [number, unknown][]) {
    const sent: unknown[] = [];
    vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
      const path = String(url).replace("/wishlists/api", "");
      let status = 200;
      let body: unknown = path === "/me" ? ADMIN : dashboardRead(path);
      if (init?.method === "POST" && path === "/admin/families/1/members") {
        sent.push(JSON.parse(String(init.body)));
        [status, body] = answers.shift() ?? [500, { error: "internal", message: "No answer." }];
      }
      return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
    }));
    return sent;
  }

  it("adds one member from the Members table's last row and keeps the address on duplicate or invalid", async () => {
    const sent = serveMembers([
      [200, { added: [], skipped: ["ann@example.com"], invalid: [] }],
      [200, { added: [], skipped: [], invalid: ["nope"] }],
      [200, { added: ["cy@example.com"], skipped: [], invalid: [] }],
    ]);
    visit("/admin/families/1");
    expect(screen.queryByRole("textbox", { name: "Add by email" })).toBeNull();
    const open = await screen.findByRole("button", { name: "+ Add member" });
    expect(open.closest("tr")?.querySelector("td")?.getAttribute("colspan")).toBe("5");
    fireEvent.click(open);
    const field = screen.getByRole("textbox", { name: "Member email" }) as HTMLInputElement;
    expect(document.activeElement).toBe(field);

    fireEvent.change(field, { target: { value: "ann@example.com" } });
    fireEvent.submit(field.closest("form")!);
    expect(await screen.findByText("ann@example.com is already a member.")).toBeTruthy();
    expect(field.value).toBe("ann@example.com");

    fireEvent.change(field, { target: { value: "nope" } });
    fireEvent.submit(field.closest("form")!);
    expect(await screen.findByText("nope isn't a valid email address.")).toBeTruthy();
    expect(field.value).toBe("nope");

    fireEvent.change(field, { target: { value: "cy@example.com" } });
    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    expect(await screen.findByText("Added cy@example.com.")).toBeTruthy();
    expect(sent).toEqual([{ emails: ["ann@example.com"] }, { emails: ["nope"] }, { emails: ["cy@example.com"] }]);
    expect(screen.queryByRole("textbox", { name: "Member email" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "+ Add member" }));
  });

  it("keeps the member address on a failed add, and cancels with Escape or Cancel", async () => {
    const sent = serveMembers([[400, { error: "bad_request", message: "Try again." }]]);
    visit("/admin/families/1");
    fireEvent.click(await screen.findByRole("button", { name: "+ Add member" }));
    let field = screen.getByRole("textbox", { name: "Member email" }) as HTMLInputElement;
    fireEvent.change(field, { target: { value: "dee@example.com" } });
    fireEvent.submit(field.closest("form")!);
    fireEvent.submit(field.closest("form")!);
    expect(await screen.findByText("Try again.")).toBeTruthy();
    expect(sent).toHaveLength(1);
    expect(field.value).toBe("dee@example.com");

    fireEvent.keyDown(field, { key: "Escape" });
    expect(screen.queryByRole("textbox", { name: "Member email" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "+ Add member" }));

    fireEvent.click(screen.getByRole("button", { name: "+ Add member" }));
    field = screen.getByRole("textbox", { name: "Member email" }) as HTMLInputElement;
    expect(field.value).toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("textbox", { name: "Member email" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "+ Add member" }));
    expect(sent).toHaveLength(1);
  });

  it("returns to Admin from a family, with no All families link", async () => {
    serve((_m, path) => (path === "/me" ? [200, ADMIN] : [200, dashboardRead(path)]));
    visit("/admin/families/1");
    const back = await screen.findByRole("link", { name: "← Return to Admin" });
    expect(back.getAttribute("href")).toBe("/wishlists/admin");
    expect(screen.queryByRole("link", { name: "← Return to Dashboard" })).toBeNull();
    expect(screen.queryByRole("link", { name: "All families" })).toBeNull();
  });

  it("adds a family from the Families table's last row, even with no families yet", async () => {
    let families: unknown[] = [];
    const calls = serve((method, path) => {
      if (path === "/me") return [200, ADMIN];
      if (path === "/admin/overview") return [200, { season: 2026, profiles: [] }];
      if (method === "POST" && path === "/admin/families") {
        families = [{ ...FAMILY, id: 9, name: "QC", member_count: 0 }];
        return [200, { ...FAMILY, id: 9, name: "QC", members: [] }];
      }
      if (path === "/admin/families") return [200, { families }];
      return adminRead(path);
    });
    visit("/admin");
    expect(await screen.findByText("No families yet.")).toBeTruthy();
    expect(screen.getAllByRole("heading", { name: "Families" })).toHaveLength(1);
    expect(screen.queryByRole("heading", { name: "New family" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "All families" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "+ Add family" }));
    let field = screen.getByRole("textbox", { name: "Family name" }) as HTMLInputElement;
    expect(document.activeElement).toBe(field);
    fireEvent.change(field, { target: { value: "Temp" } });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("textbox", { name: "Family name" })).toBeNull();
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "+ Add family" }));
    expect(calls).not.toContain("POST /admin/families");

    fireEvent.click(screen.getByRole("button", { name: "+ Add family" }));
    field = screen.getByRole("textbox", { name: "Family name" }) as HTMLInputElement;
    expect(field.value).toBe("");
    fireEvent.change(field, { target: { value: "QC" } });
    fireEvent.submit(field.closest("form")!);
    expect(await screen.findByRole("link", { name: "QC" })).toBeTruthy();
    expect(calls.filter((c) => c === "POST /admin/families")).toHaveLength(1);
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Family name" })).toBeNull());
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "+ Add family" }));
    expect(window.location.pathname).toBe("/wishlists/admin");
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

  it("shows the families and the season overview on /admin, zero-idea people first, without the old chips", async () => {
    const overview = { season: 2026, profiles: [
      { id: 1, name: "Ann", kind: "person", families: ["Smiths"], item_count: 3 },
      { id: 2, name: "Zed", kind: "person", families: ["Smiths"], item_count: 0 },
      { id: 3, name: "Bo", kind: "kid", families: [], item_count: 0 },
    ] };
    serve((_m, path) => (path === "/me" ? [200, ADMIN] : adminRead(path, overview)));
    visit("/admin");
    expect(await screen.findByRole("link", { name: "Smiths" })).toBeTruthy();
    await screen.findByRole("heading", { name: "Overview 2026" });
    const table = screen.getByRole("table", { name: "Profiles" });
    const names = within(table).getAllByRole("row").slice(1).map((r) => r.querySelector("td")?.textContent);
    expect(names).toEqual(["Bo", "Zed", "Ann"]);
    for (const chip of ["Kids", "Nuclear families", "Overview"]) expect(screen.queryByRole("link", { name: chip })).toBeNull();
  });

  it("keeps the families list when the overview fails", async () => {
    serve((_m, path) =>
      path === "/me" ? [200, ADMIN]
        : path === "/admin/overview" ? [500, { error: "internal", message: "Overview down." }]
          : adminRead(path));
    visit("/admin");
    expect(await screen.findByText(/Overview down\./)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Smiths" })).toBeTruthy();
  });

  it.each(["/admin/overview", "/admin/kids", "/admin/nuclear"])("redirects %s to /admin", async (old) => {
    serve((_m, path) => (path === "/me" ? [200, ADMIN] : adminRead(path)));
    visit(old);
    expect(await screen.findByRole("heading", { name: "Families" })).toBeTruthy();
    expect(window.location.pathname).toBe("/wishlists/admin");
  });

  describe("nuclear families on /admin", () => {
    const PEOPLE = [
      { email: "ann@example.com", name: "Ann", signed_in: true },
      { email: "bob@example.com", name: null, signed_in: false },
      { email: "cy@example.com", name: "Cy", signed_in: true },
    ];
    const SHARED = { id: 10, name: "Shared", members: [{ email: "ann@example.com", name: "Ann", signed_in: true }], kids: [] };
    const OTHER = { id: 11, name: "Other", members: [{ email: "cy@example.com", name: "Cy", signed_in: true }],
                    kids: [{ id: 5, name: "Bo", ideas: 2 }] };

    /** /admin with households "Other" (cy's, with Bo) and "Shared" (ann's); people ann, pending bob and cy. Writes
     * answer from `write` (default: success). `bodies()` lists the writes. */
    function serveAdmin(write?: (method: string, path: string) => [number, unknown]) {
      const calls = serve((method, path) => {
        if (method !== "GET") {
          if (write) return write(method, path);
          return [200, path === "/admin/nuclear-families/10/members"
            ? { added: ["bob@example.com"], skipped: [], invalid: [], elsewhere: [] } : {}];
        }
        if (path === "/me") return [200, ADMIN];
        if (path === "/admin/nuclear-families") return [200, [OTHER, SHARED]];
        if (path === "/admin/people") return [200, { people: PEOPLE }];
        return adminRead(path);
      });
      const fetchMock = vi.mocked(fetch);
      const bodies = () => fetchMock.mock.calls
        .filter(([, init]) => init?.method && init.method !== "GET")
        .map(([url, init]) => [init?.method, String(url).replace("/wishlists/api", ""), init?.body ? JSON.parse(String(init.body)) : null]);
      return { calls, bodies };
    }

    function optionTexts(select: HTMLElement): string[] {
      return within(select).getAllByRole("option").slice(1).map((o) => o.textContent ?? "");
    }

    /** Open a household's disclosure (collapsed at first) and return its group. */
    async function expand(name: string): Promise<HTMLElement> {
      const toggle = await screen.findByRole("button", { name, expanded: false });
      fireEvent.click(toggle);
      expect(toggle.getAttribute("aria-expanded")).toBe("true");
      return screen.getByRole("group", { name });
    }

    it("shows every household as a collapsed row that opens to one table of adults and kids", async () => {
      serveAdmin();
      visit("/admin");
      expect(await screen.findByRole("heading", { name: "Nuclear families" })).toBeTruthy();
      const other = await screen.findByRole("button", { name: "Other", expanded: false });
      expect(screen.getByRole("button", { name: "Shared", expanded: false })).toBeTruthy();
      expect(screen.queryByRole("table", { name: "Other members" })).toBeNull();
      expect(screen.queryByRole("button", { name: "Edit Other" })).toBeNull();
      const group = await expand("Other");
      const rows = within(within(group).getByRole("table", { name: "Other members" })).getAllByRole("row").slice(1, 3);
      expect(rows.map((r) => within(r).getAllByRole("cell").slice(0, 3).map((c) => c.textContent))).toEqual([
        ["Cy", "Adult", "cy@example.com"],
        ["Bo", "Kid", "2 ideas"],
      ]);
      expect(within(group).getByRole("button", { name: "+ Add adult" })).toBeTruthy();
      expect(within(group).getByRole("button", { name: "+ Add kid" })).toBeTruthy();
      expect(within(group).getByRole("button", { name: "Edit Other" })).toBeTruthy();
      fireEvent.click(other);
      expect(screen.queryByRole("table", { name: "Other members" })).toBeNull();
    });

    it("renames a household inline with Save, and Cancel restores the name and focus", async () => {
      const { bodies } = serveAdmin();
      visit("/admin");
      const group = await expand("Shared");
      fireEvent.click(within(group).getByRole("button", { name: "Edit Shared" }));
      const field = screen.getByRole("textbox", { name: "Name of Shared" }) as HTMLInputElement;
      expect(document.activeElement).toBe(field);
      fireEvent.change(field, { target: { value: "Nope" } });
      fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
      expect(screen.queryByRole("textbox", { name: "Name of Shared" })).toBeNull();
      await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("button", { name: "Edit Shared" })));
      expect(bodies()).toEqual([]);
      fireEvent.click(screen.getByRole("button", { name: "Edit Shared" }));
      expect((screen.getByRole("textbox", { name: "Name of Shared" }) as HTMLInputElement).value).toBe("Shared");
      fireEvent.change(screen.getByRole("textbox", { name: "Name of Shared" }), { target: { value: "Ann's" } });
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
      await waitFor(() => expect(bodies()).toEqual([["PATCH", "/admin/nuclear-families/10", { name: "Ann's" }]]));
      await waitFor(() => expect(screen.queryByRole("textbox", { name: "Name of Shared" })).toBeNull());
      // The panel stays open after the write.
      expect(screen.getByRole("button", { name: "Shared", expanded: true })).toBeTruthy();
    });

    it("adds an adult from a dropdown of everyone on a family roster, keeping the panel open", async () => {
      const { calls, bodies } = serveAdmin();
      visit("/admin");
      const shared = await expand("Shared");
      fireEvent.click(within(shared).getByRole("button", { name: "+ Add adult" }));
      const adults = within(shared).getByRole("combobox", { name: "Adult to add to Shared" });
      expect(optionTexts(adults)).toEqual(["bob@example.com · not signed in yet", "Cy (cy@example.com) (in Other)"]);
      expect((within(adults).getByRole("option", { name: /Cy/ }) as HTMLOptionElement).disabled).toBe(true);
      const before = calls.filter((c) => c === "GET /admin/nuclear-families").length;
      fireEvent.change(adults, { target: { value: "bob@example.com" } });
      fireEvent.click(within(shared).getByRole("button", { name: "Add" }));
      await waitFor(() =>
        expect(bodies()).toEqual([["POST", "/admin/nuclear-families/10/members", { emails: ["bob@example.com"] }]]));
      await waitFor(() =>
        expect(calls.filter((c) => c === "GET /admin/nuclear-families").length).toBeGreaterThan(before));
      expect(screen.getByRole("button", { name: "Shared", expanded: true })).toBeTruthy();
    });

    it("adds a kid by typing a name, with no suggestions, and keeps the name when it's taken", async () => {
      let fail = true;
      const { bodies } = serveAdmin(() => fail ? [409, { error: "exists", message: "There is already a kid named Bo." }]
        : [201, { ...SHARED, kids: [{ id: 6, name: "Dee", ideas: 0 }] }]);
      visit("/admin");
      const group = await expand("Shared");
      fireEvent.click(within(group).getByRole("button", { name: "+ Add kid" }));
      const field = within(group).getByRole("textbox", { name: "Kid to add to Shared" }) as HTMLInputElement;
      expect(field.getAttribute("list")).toBeNull();
      expect(group.querySelector("datalist")).toBeNull();
      fireEvent.change(field, { target: { value: "Bo" } });
      fireEvent.click(within(group).getByRole("button", { name: "Add" }));
      expect((await screen.findByRole("alert")).textContent).toContain("already a kid named Bo");
      expect(field.value).toBe("Bo");
      fail = false;
      fireEvent.change(field, { target: { value: " Dee " } });
      fireEvent.click(within(group).getByRole("button", { name: "Add" }));
      await waitFor(() => expect(bodies().slice(-1)[0]).toEqual(["POST", "/admin/nuclear-families/10/kids", { name: "Dee" }]));
      await waitFor(() => expect(within(group).queryByRole("textbox", { name: "Kid to add to Shared" })).toBeNull());
    });

    it("warns that removing a kid with ideas deletes the kid and their wishlist", async () => {
      const { bodies } = serveAdmin();
      visit("/admin");
      const group = await expand("Other");
      const bo = within(within(group).getByRole("table", { name: "Other members" })).getAllByRole("row")[2];
      fireEvent.click(within(bo).getByRole("button", { name: "Remove" }));
      expect(screen.getByRole("heading", { name: "Remove Bo from Other?" })).toBeTruthy();
      expect(screen.getByText(/Bo will be deleted, with their wishlist of 2 ideas/)).toBeTruthy();
      fireEvent.click(screen.getByRole("button", { name: "Delete kid and wishlist" }));
      await waitFor(() => expect(bodies()).toEqual([["DELETE", "/admin/nuclear-families/11/kids/5", null]]));
    });

    it("creates a household that belongs to no family", async () => {
      const { bodies } = serveAdmin();
      visit("/admin");
      await screen.findByRole("button", { name: "Other", expanded: false });
      fireEvent.change(screen.getByRole("textbox", { name: "New nuclear family name" }), { target: { value: "Zeds" } });
      fireEvent.click(screen.getByRole("button", { name: "Create" }));
      await waitFor(() => expect(bodies()).toEqual([["POST", "/admin/nuclear-families", { name: "Zeds" }]]));
    });
  });
});
