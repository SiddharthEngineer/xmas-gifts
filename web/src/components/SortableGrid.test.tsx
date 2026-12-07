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

describe("SortableGrid keyboard reorder on a scrolled page", () => {
  // A 768 px viewport scrolled to 700 px, over a grid that starts 1000 px down the page with 100×150 px cells: row 2
  // (Gift C, Gift D) sits mid-screen and row 1 in the top half. Moving Gift C up to the end of row 1 is diagonal, so the
  // keyboard sensor scrolls the page for the vertical part. A smooth scroll that hasn't landed yet never moves anything
  // here, as when the keys come faster than the animation.
  let scrollY = 700;
  const root = document.documentElement;

  function scrolledCellRect(this: Element): DOMRect {
    let el: Element | null = this;
    while (el && !el.parentElement?.classList.contains("gift-grid")) el = el.parentElement;
    const index = el ? Array.from(el.parentElement!.children).indexOf(el) : 0;
    const x = (index % 3) * 100;
    const y = 1000 + Math.floor(index / 3) * 150 - scrollY;
    return { x, y, left: x, top: y, width: 100, height: 150, right: x + 100, bottom: y + 150, toJSON: () => ({}) };
  }

  beforeEach(() => {
    scrollY = 700;
    vi.spyOn(Element.prototype, "getBoundingClientRect").mockImplementation(scrolledCellRect);
    Object.defineProperty(document, "scrollingElement", { configurable: true, get: () => root });
    Object.defineProperty(root, "scrollTop", { configurable: true, get: () => scrollY, set: (v) => (scrollY = v) });
    Object.defineProperty(root, "scrollHeight", { configurable: true, get: () => 3000 });
    Object.defineProperty(root, "scrollWidth", { configurable: true, get: () => window.innerWidth });
    root.scrollBy = ((options: ScrollToOptions) => {
      if (options.behavior === "smooth") return;
      scrollY += options.top ?? 0;
      window.dispatchEvent(new Event("scroll"));
    }) as Element["scrollBy"];
    root.scrollTo = ((options: ScrollToOptions) => {
      if (options.behavior === "smooth") return;
      scrollY = options.top ?? scrollY;
      window.dispatchEvent(new Event("scroll"));
    }) as Element["scrollTo"];
  });

  afterEach(() => {
    for (const key of ["scrollTop", "scrollHeight", "scrollWidth", "scrollBy", "scrollTo"]) {
      delete (root as unknown as Record<string, unknown>)[key];
    }
    delete (document as unknown as Record<string, unknown>).scrollingElement;
  });

  it("ArrowUp from the start of row 2 moves the gift one place earlier and scrolls up", async () => {
    const onReorder = renderGrid();
    const handle = screen.getByRole("button", { name: "Drag to reorder Gift C" });
    handle.focus();
    await press(handle, "Space");
    await press(handle, "ArrowUp");
    expect(screen.getByRole("status").textContent).toContain("Moved over Gift B, position 2 of 4.");
    await press(handle, "Space");
    expect(onReorder).toHaveBeenCalledWith([1, 3, 2, 4]);
    expect(scrollY).toBe(550);
  });

  it("ArrowDown from the end of row 1 moves the gift one place later", async () => {
    const onReorder = renderGrid();
    const handle = screen.getByRole("button", { name: "Drag to reorder Gift B" });
    handle.focus();
    await press(handle, "Space");
    await press(handle, "ArrowDown");
    expect(screen.getByRole("status").textContent).toContain("Moved over Gift C, position 3 of 4.");
    await press(handle, "Space");
    expect(onReorder).toHaveBeenCalledWith([1, 3, 2, 4]);
  });
});
