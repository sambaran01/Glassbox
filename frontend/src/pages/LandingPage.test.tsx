import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it } from "vitest";
import LandingPage from "./LandingPage";

describe("public landing page", () => {
  afterEach(cleanup);
  it("explains the transparent workflow and links to existing routes", () => {
    render(<MemoryRouter><LandingPage /></MemoryRouter>);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent("Every AutoML decision, in view.");
    expect(screen.getByRole("link", { name: "Workspace" })).toHaveAttribute("href", "/workspace");
    expect(screen.getAllByRole("link", { name: "Open workspace" }).every((link) => link.getAttribute("href") === "/workspace")).toBe(true);
    expect(screen.getByRole("link", { name: "See the evidence" })).toHaveAttribute("href", "#evidence");
    expect(screen.getByText(/training and generated-code execution remain disabled/i)).toBeInTheDocument();
    expect(screen.getByText(/split and pipeline checks were unsupported/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Read the benchmark report" })).toHaveAttribute("href", "https://github.com/sambaran01/Glassbox/blob/main/docs/audits/real-world-ml-benchmarks-v1.0.md");
    expect(screen.queryByText(/Hosted M6 acceptance remains pending/)).not.toBeInTheDocument();
  });
  it("opens and dismisses mobile navigation", () => {
    const { container } = render(<MemoryRouter><LandingPage /></MemoryRouter>);
    const menuButton = container.querySelector<HTMLButtonElement>(".landing-menu-toggle")!;
    fireEvent.click(menuButton);
    expect(menuButton).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(within(screen.getByRole("navigation", { name: "Public navigation" })).getByRole("link", { name: "Workflow" }));
    expect(menuButton).toHaveAttribute("aria-expanded", "false");
  });
  it("labels authentic product images and exposes full-size inspection", () => {
    render(<MemoryRouter><LandingPage /></MemoryRouter>);
    expect(screen.getAllByRole("img", { name: /Bike Sharing workspace showing the dataset profile and Decision Ledger evidence/ }).every((image) => image.getAttribute("src") === "/brand/product-overview.webp")).toBe(true);
    expect(screen.getByRole("link", { name: "Open full-size Bike Sharing workspace capture" })).toHaveAttribute("href", "/brand/product-overview.webp");
    expect(screen.getByRole("tab", { name: "Leakage evidence" })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Generated code" })).toBeInTheDocument();
  });
});
