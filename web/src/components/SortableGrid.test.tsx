import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SortableGrid } from "./SortableGrid";

const ITEMS = [1, 2, 3, 4].map((id) => ({ id, title: `Gift ${String.fromCharCode(64 + id)}` }));

// jsdom has no layout: place each grid cell in a 3-column grid of 100 px squares, like the 1024 px editor where the
// "Add a gift" card takes the first cell and the 3rd gift starts row 2.
function cellRect(this: Element): DOMRect {
  let el: Element | null = this;
  while (el && !el.parentElement?.classList.contains("gift-grid")) el = el.parentElement;
  const index = el ? Array.from(el.parentElement!.children).indexOf(el) : 0;
  const x = (index % 3) * 100;
  const y = Math.floor(index / 3) * 100;
  return { x, y, left: x, top: y, width: 100, height: 100, right: x + 100, bottom: y + 100, toJSON: () => ({}) };
}

beforeEach(() => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(cellRect);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function renderGrid() {
  const onReorder = vi.fn();
  render(
    <SortableGrid
      items={ITEMS}
      before={<div className="add-card">Add a gift</div>}
      render={(item, handle) => (
        <div>
          {handle}
          {item.title}
        </div>
      )}
      onReorder={onReorder}
    />,
  );
  return onReorder;
}

async function press(el: Element, code: string) {
  await act(async () => {
    fireEvent.keyDown(el, { code, key: code === "Space" ? " " : code });
    // The keyboard sensor adds its keydown listener on a timeout after pick-up.
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("SortableGrid keyboard reorder", () => {
  it("ArrowUp from the start of row 2 moves the gift one place earlier, past the Add card", async () => {
    const onReorder = renderGrid();
    const handle = screen.getByRole("button", { name: "Drag to reorder Gift C" });
    handle.focus();
    await press(handle, "Space");
    await press(handle, "ArrowUp");
    await press(handle, "Space");
    expect(onReorder).toHaveBeenCalledWith([1, 3, 2, 4]);
  });

  it("ArrowRight moves the gift one place later", async () => {
    const onReorder = renderGrid();
    const handle = screen.getByRole("button", { name: "Drag to reorder Gift B" });
    handle.focus();
    await press(handle, "Space");
    await press(handle, "ArrowRight");
    await press(handle, "Space");
    expect(onReorder).toHaveBeenCalledWith([1, 3, 2, 4]);
  });

  it("ArrowLeft on the first gift stays put", async () => {
    const onReorder = renderGrid();
    const handle = screen.getByRole("button", { name: "Drag to reorder Gift A" });
    handle.focus();
    await press(handle, "Space");
    await press(handle, "ArrowLeft");
    await press(handle, "Space");
    expect(onReorder).not.toHaveBeenCalled();
  });

  it("announces the gifts by title and position, never by id", async () => {
    renderGrid();
    const handle = screen.getByRole("button", { name: "Drag to reorder Gift C" });
    handle.focus();
    const live = () => screen.getByRole("status").textContent ?? "";
    await press(handle, "Space");
    expect(live()).toContain("Picked up Gift C");
    await press(handle, "ArrowUp");
    expect(live()).toContain("Moved over Gift B, position 2 of 4.");
    await press(handle, "Space");
    expect(live()).toContain("Dropped Gift C at position 2 of 4.");
    expect(live()).not.toMatch(/Draggable item|droppable area/);
  });

  it("announces a cancel with the original position", async () => {
    renderGrid();
    const handle = screen.getByRole("button", { name: "Drag to reorder Gift C" });
    handle.focus();
    await press(handle, "Space");
    await press(handle, "ArrowUp");
    await press(handle, "Escape");
    expect(screen.getByRole("status").textContent).toContain("Cancelled. Gift C is back at position 3.");
  });
});
