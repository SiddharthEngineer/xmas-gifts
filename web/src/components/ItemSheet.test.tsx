import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ItemSheet, parsePrice } from "./ItemSheet";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function stubFetch(handler: (method: string, path: string, body: unknown) => unknown) {
  const fetch = vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const payload = handler(init?.method ?? "GET", String(url).replace("/wishlists/api", ""), body);
    return new Response(JSON.stringify(payload), { status: 200, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}

describe("parsePrice", () => {
  it("turns dollars into cents", () => {
    expect(parsePrice("12.5")).toBe(1250);
    expect(parsePrice("$1,299.99")).toBe(129999);
    expect(parsePrice("  ")).toBeNull();
    expect(parsePrice("abc")).toBeUndefined();
    expect(parsePrice("1.234")).toBeUndefined();
  });
});

describe("ItemSheet", () => {
  it("fills empty fields from the link preview, keeps typed ones, and creates the item in cents", async () => {
    const sent: unknown[] = [];
    stubFetch((method, path, body) => {
      if (path === "/items/preview") return { title: "Robot kit", price_cents: 2500, currency: "USD",
        image_url: "https://example.com/r.png", site_name: "example.com" };
      sent.push([method, path, body]);
      return { id: 9, ...(body as object) };
    });
    const onSaved = vi.fn();
    render(<ItemSheet profileId={3} item={null} onSaved={onSaved} onClose={() => {}} />);
    fireEvent.change(screen.getByLabelText(/Description/), { target: { value: "Blue please" } });
    fireEvent.change(screen.getByLabelText(/Price/), { target: { value: "20" } });
    const link = screen.getByLabelText(/Link/);
    fireEvent.change(link, { target: { value: "https://example.com/robot" } });
    fireEvent.blur(link);
    await waitFor(() => expect((screen.getByLabelText(/Title/) as HTMLInputElement).value).toBe("Robot kit"));
    expect((screen.getByLabelText(/Price/) as HTMLInputElement).value).toBe("20");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
    expect(sent).toEqual([["POST", "/profiles/3/items", { title: "Robot kit", description: "Blue please",
      url: "https://example.com/robot", price_cents: 2000, currency: "USD", image_url: "https://example.com/r.png",
      quantity: 1, most_wanted: false }]]);
  });
});
