import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import LandingPage from "./LandingPage";

describe("public landing page", () => {
  afterEach(cleanup);
  it("connects calls to action to existing routes and qualifies evidence", () => {
    render(<MemoryRouter><LandingPage /></MemoryRouter>);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Machine learning");
    for (const name of ["Launch Glassbox", "Open Workspace", "Open Glassbox"]) {
      expect(screen.getByRole("link", { name })).toHaveAttribute("href", "/workspace");
    }
    expect(screen.getByRole("link", { name: "Explore the platform" })).toHaveAttribute("href", "#showcase");
    expect(screen.getByText(/split and pipeline checks were unsupported/)).toBeInTheDocument();
    expect(screen.getByText(/Hosted M6 acceptance remains pending/)).toBeInTheDocument();
  });
  it("opens and dismisses mobile navigation", () => {
    const { container } = render(<MemoryRouter><LandingPage /></MemoryRouter>);
    const menuButton = container.querySelector<HTMLButtonElement>(".landing-menu-toggle")!;
    fireEvent.click(menuButton);
    expect(menuButton).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(within(screen.getByRole("navigation", { name: "Public navigation" })).getByRole("link", { name: "Platform" }));
    expect(menuButton).toHaveAttribute("aria-expanded", "false");
  });
  it("labels authentic product images and exposes full-size inspection", () => {
    render(<MemoryRouter><LandingPage /></MemoryRouter>);
    expect(screen.getAllByRole("img", { name: "Actual Glassbox dataset overview view" }).every((image) => image.getAttribute("src") === "/brand/product-overview.webp")).toBe(true);
    expect(screen.getAllByRole("link", { name: "Open full-size Dataset overview screenshot" }).every((link) => link.getAttribute("href") === "/brand/product-overview.webp")).toBe(true);
  });
});
