import { useEffect, useRef, useState, type PointerEvent, type ReactNode } from "react";
import { cn } from "../../lib/cn";

/** Small accessible spotlight/border treatment adapted for Glassbox data panels. */
export function MagicBentoCard({
  children,
  className,
  label,
}: {
  children: ReactNode;
  className?: string;
  label?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const element = ref.current;
    if (!element || !("IntersectionObserver" in window)) {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry?.isIntersecting) {
          setVisible(true);
          observer.disconnect();
        }
      },
      { threshold: 0.05 },
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  function trackPointer(event: PointerEvent<HTMLDivElement>) {
    if (event.pointerType === "touch") return;
    const bounds = event.currentTarget.getBoundingClientRect();
    const x = event.clientX - bounds.left;
    const y = event.clientY - bounds.top;
    if (!Number.isFinite(x) || !Number.isFinite(y)) return;
    event.currentTarget.style.setProperty("--spotlight-x", `${x}px`);
    event.currentTarget.style.setProperty("--spotlight-y", `${y}px`);
  }

  return (
    <div
      ref={ref}
      className={cn("magic-bento-card", visible && "magic-bento-visible", className)}
      aria-label={label}
      onPointerMove={trackPointer}
    >
      {children}
    </div>
  );
}
