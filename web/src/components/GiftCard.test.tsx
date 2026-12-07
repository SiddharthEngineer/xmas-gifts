import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { GiverItem, OwnerItem } from "../api";
import { GiftCard } from "./GiftCard";

const BASE: OwnerItem = {
  id: 1, title: "Lego set", description: "The big one", url: "https://www.example.com/lego", price_cents: 4999,
  currency: "USD", image_url: null, quantity: 2, most_wanted: true, position: 0, edited_at: null,
};

function giver(extra: Partial<GiverItem> = {}): GiverItem {
  return { ...BASE, claimed: false, claimed_by_me: false, claimed_by: null, ...extra };
}

afterEach(cleanup);

describe("GiftCard", () => {
  it("shows the gift: title, price, store, description, star, quantity, Visit store", () => {
    render(<GiftCard item={giver()} mode="giver" onClaim={() => {}} />);
    expect(screen.getByRole("heading", { name: "Lego set" })).toBeTruthy();
    expect(screen.getByText("$49.99")).toBeTruthy();
    expect(screen.getByText("example.com")).toBeTruthy();
    expect(screen.getByText("The big one")).toBeTruthy();
    expect(screen.getByText(/Most wanted/)).toBeTruthy();
    expect(screen.getByText("×2")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Visit store" }).getAttribute("href")).toBe(BASE.url);
  });

  it("giver: unclaimed offers Claim", () => {
    const onClaim = vi.fn();
    render(<GiftCard item={giver()} mode="giver" onClaim={onClaim} onUnclaim={() => {}} />);
    fireEvent.click(screen.getByRole("button", { name: "Claim" }));
    expect(onClaim).toHaveBeenCalled();
    expect(screen.queryByText(/Claimed/)).toBeNull();
    expect(screen.queryByRole("button", { name: "Unclaim" })).toBeNull();
  });

  it("giver: claimed by someone else is dimmed with no actions", () => {
    render(<GiftCard item={giver({ claimed: true })} mode="giver" onClaim={() => {}} onUnclaim={() => {}} />);
    expect(screen.getByText("Claimed")).toBeTruthy();
    expect(screen.getByRole("article").className).toContain("dimmed");
    expect(screen.queryByRole("button", { name: "Claim" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Unclaim" })).toBeNull();
  });

  it("giver: claimed by me offers Unclaim", () => {
    const onUnclaim = vi.fn();
    render(<GiftCard item={giver({ claimed: true, claimed_by_me: true })} mode="giver" onClaim={() => {}}
      onUnclaim={onUnclaim} />);
    expect(screen.getByText("Claimed by you")).toBeTruthy();
    expect(screen.getByRole("article").className).not.toContain("dimmed");
    fireEvent.click(screen.getByRole("button", { name: "Unclaim" }));
    expect(onUnclaim).toHaveBeenCalled();
  });

  it("giver: claimed by someone in my nuclear family names them and offers Unclaim", () => {
    const onUnclaim = vi.fn();
    render(<GiftCard item={giver({ claimed: true, claimed_by_me: true, claimed_by: "Ana" })} mode="giver"
      onClaim={() => {}} onUnclaim={onUnclaim} />);
    expect(screen.getByText("Claimed by Ana")).toBeTruthy();
    expect(screen.queryByText("Claimed by you")).toBeNull();
    expect(screen.getByRole("article").className).not.toContain("dimmed");
    fireEvent.click(screen.getByRole("button", { name: "Unclaim" }));
    expect(onUnclaim).toHaveBeenCalled();
  });

  it("owner: Edit and Delete, and nothing about claims even if the item carries claim fields", () => {
    const onEdit = vi.fn();
    const onDelete = vi.fn();
    render(<GiftCard item={giver({ claimed: true, claimed_by_me: true, claimed_by: "Ana" })} mode="owner" onClaim={() => {}}
      onUnclaim={() => {}} onEdit={onEdit} onDelete={onDelete} />);
    expect(screen.queryByText(/claim/i)).toBeNull();
    expect(screen.queryByRole("button", { name: /claim/i })).toBeNull();
    expect(screen.getByRole("article").className).not.toContain("dimmed");
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(onEdit).toHaveBeenCalled();
    expect(onDelete).toHaveBeenCalled();
  });

  it("falls back to the placeholder when the image fails", () => {
    const { container } = render(<GiftCard item={{ ...BASE, image_url: "https://example.com/x.png" }} mode="owner" />);
    const img = container.querySelector("img")!;
    fireEvent.error(img);
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("svg")).toBeTruthy();
  });
});
