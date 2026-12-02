import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { OwnerItem } from "../api";
import { SeasonReview } from "./SeasonReview";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function item(id: number, title: string, price_cents: number | null = null): OwnerItem {
  return { id, title, description: "", url: null, price_cents, currency: "USD", image_url: null, quantity: 1,
    most_wanted: false, position: id, edited_at: null };
}

const pending = [item(1, "Lego set", 4999), item(2, "Scarf"), item(3, "Book", 1200)];

function stubFetch(reviewItems: OwnerItem[]) {
  const sent: unknown[] = [];
  vi.stubGlobal("fetch", vi.fn(async (url: RequestInfo | URL, init?: RequestInit) => {
    const path = String(url).replace("/wishlists/api", "");
    const method = init?.method ?? "GET";
    if (method === "POST") sent.push([path, JSON.parse(String(init!.body))]);
    const payload = method === "GET" ? { season: 2026, items: reviewItems } : { items: [] };
    return new Response(JSON.stringify(payload), { status: 200, headers: { "Content-Type": "application/json" } });
  }));
  return sent;
}

function respond(payload: unknown, status = 200) {
  return new Response(JSON.stringify(payload), { status, headers: { "Content-Type": "application/json" } });
}

function row(title: string) {
  return within(screen.getByRole("group", { name: title }));
}

describe("SeasonReview", () => {
  it("shows nothing when there is nothing to review", async () => {
    stubFetch([]);
    const { container } = render(<SeasonReview profileId={4} onDone={() => {}} />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container.innerHTML).toBe("");
  });

  it("defaults to Keep, toggles rows and sends keep / remove", async () => {
    const sent = stubFetch(pending);
    const onDone = vi.fn();
    render(<SeasonReview profileId={4} onDone={onDone} />);
    await screen.findByText("Keep last year's ideas?");
    screen.getByText("$49.99");
    for (const i of pending)
      expect(row(i.title).getByRole("button", { name: "Keep" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(row("Scarf").getByRole("button", { name: "Remove" }));
    expect(row("Scarf").getByRole("button", { name: "Remove" }).getAttribute("aria-pressed")).toBe("true");
    expect(row("Scarf").getByRole("button", { name: "Keep" }).getAttribute("aria-pressed")).toBe("false");

    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(sent).toEqual([["/profiles/4/review", { keep: [1, 3], remove: [2] }]]);
    expect(screen.queryByText("Keep last year's ideas?")).toBeNull();
  });

  it("Remove all then Keep all, flipping one back", async () => {
    const sent = stubFetch(pending);
    render(<SeasonReview profileId={4} onDone={() => {}} />);
    await screen.findByText("Keep last year's ideas?");

    fireEvent.click(screen.getByRole("button", { name: "Remove all" }));
    for (const i of pending)
      expect(row(i.title).getByRole("button", { name: "Remove" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Keep all" }));
    for (const i of pending)
      expect(row(i.title).getByRole("button", { name: "Keep" }).getAttribute("aria-pressed")).toBe("true");

    fireEvent.click(screen.getByRole("button", { name: "Remove all" }));
    fireEvent.click(row("Book").getByRole("button", { name: "Keep" }));
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(sent).toEqual([["/profiles/4/review", { keep: [3], remove: [1, 2] }]]));
  });

  it("on bad_review reloads the pending items and closes when none are left", async () => {
    let gets = 0;
    vi.stubGlobal("fetch", vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      if ((init?.method ?? "GET") === "GET") return respond({ season: 2026, items: gets++ === 0 ? pending : [] });
      return respond({ error: "bad_review", message: "Choose keep or remove for every item, once each." }, 400);
    }));
    const onDone = vi.fn();
    render(<SeasonReview profileId={4} onDone={onDone} />);
    await screen.findByText("Keep last year's ideas?");
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(onDone).toHaveBeenCalled());
    expect(screen.queryByText("Keep last year's ideas?")).toBeNull();
  });

  it("on bad_review shows the fresh list; after another failure Not now closes it", async () => {
    let gets = 0;
    vi.stubGlobal("fetch", vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      if ((init?.method ?? "GET") === "GET") return respond({ season: 2026, items: gets++ === 0 ? pending : [pending[2]] });
      if (gets < 3) return respond({ error: "bad_review", message: "Choose keep or remove." }, 400);
      return respond({ error: "server", message: "Something broke." }, 500);
    }));
    const onDone = vi.fn();
    render(<SeasonReview profileId={4} onDone={onDone} />);
    await screen.findByText("Keep last year's ideas?");
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await screen.findByText(/The list changed/);
    expect(screen.queryByText("Lego set")).toBeNull();
    screen.getByText("Book");

    gets = 3;
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await screen.findByText("Something broke.");
    fireEvent.click(screen.getByRole("button", { name: "Not now" }));
    expect(screen.queryByText("Keep last year's ideas?")).toBeNull();
    expect(onDone).not.toHaveBeenCalled();
  });
});
