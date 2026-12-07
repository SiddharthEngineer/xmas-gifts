import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import BackToDashboard from "./BackToDashboard";

afterEach(cleanup);

describe("BackToDashboard", () => {
  it("links to the dashboard under the app's basename", () => {
    render(
      <MemoryRouter basename="/wishlists" initialEntries={["/wishlists/admin"]}>
        <BackToDashboard />
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: "← Return to Dashboard" });
    expect(link.textContent).toBe("← Return to Dashboard");
    expect(link.getAttribute("href")).toBe("/wishlists");
  });
});
