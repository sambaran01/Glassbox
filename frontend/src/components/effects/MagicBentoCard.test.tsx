import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { MagicBentoCard } from "./MagicBentoCard";

afterEach(cleanup);

function movePointer(element: Element, pointerType: string, clientX: number, clientY: number) {
  const event = new MouseEvent("pointermove", { bubbles: true, clientX, clientY });
  Object.defineProperty(event, "pointerType", { value: pointerType });
  fireEvent(element, event);
}

describe("MagicBentoCard", () => {
  it("shows its content and tracks a mouse spotlight without rerendering the content", () => {
    render(<MagicBentoCard><section>Recorded dataset evidence</section></MagicBentoCard>);

    const card = screen.getByText("Recorded dataset evidence").parentElement;
    expect(card).toHaveClass("magic-bento-card", "magic-bento-visible");
    movePointer(card!, "mouse", 84, 42);

    expect(card).toHaveStyle({ "--spotlight-x": "84px", "--spotlight-y": "42px" });
    expect(screen.getByText("Recorded dataset evidence")).toBeInTheDocument();
  });

  it("does not add hover spotlight styles for touch pointers", () => {
    render(<MagicBentoCard><section>Touch content</section></MagicBentoCard>);

    const card = screen.getByText("Touch content").parentElement;
    movePointer(card!, "touch", 20, 10);

    expect(card?.style.getPropertyValue("--spotlight-x")).toBe("");
    expect(card?.style.getPropertyValue("--spotlight-y")).toBe("");
  });
});
