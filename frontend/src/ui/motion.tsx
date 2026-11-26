"use client";

import {
  AnimatePresence,
  LazyMotion,
  MotionConfig,
  MotionGlobalConfig,
  useReducedMotion,
  type AnimatePresenceProps,
} from "motion/react";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

/**
 * The elements that can move: `m.div`, `m.span`. They are the small half of the
 * animation library. The large half, what makes them move, is loaded by `Motion` below
 * after the page is shown; until it arrives they are drawn where they end up.
 */
export * as m from "motion/react-m";

const features = () => import("./motionFeatures").then((loaded) => loaded.default);

/**
 * Around everything that moves. It loads the animation features once, apart from the
 * first load, and gives a reader who asks their device for less motion none.
 * `strict` makes a full `motion.div` an error here, so the whole library cannot come
 * back into the first load by one import.
 */
export function Motion({ children }: { children: ReactNode }) {
  return (
    <LazyMotion features={features} strict>
      <MotionConfig reducedMotion="user">{children}</MotionConfig>
    </LazyMotion>
  );
}

/** Easing and springs used across the interface, so everything moves the same way. */
export const EASE_OUT = [0.16, 1, 0.3, 1] as const;
export const SPRING = { type: "spring", stiffness: 420, damping: 34, mass: 0.8 } as const;
export const SPRING_SOFT = { type: "spring", stiffness: 260, damping: 28 } as const;

/** Whether movement is switched off: by the tests (which have no frames to animate on)
    or by the reader's device setting. */
function still(reduced: boolean | null): boolean {
  return MotionGlobalConfig.skipAnimations === true || reduced === true;
}

/**
 * Lets what leaves the page animate out before it is removed. With movement switched
 * off there is nothing to wait for, so what leaves is removed at once.
 */
export function Presence({ children, ...rest }: AnimatePresenceProps & { children: ReactNode }) {
  if (MotionGlobalConfig.skipAnimations) return <>{children}</>;
  return <AnimatePresence {...rest}>{children}</AnimatePresence>;
}

/**
 * Draws what covers the page (a drawer, its scrim) at the end of the document, outside
 * the screen it belongs to: nothing the screen does to itself can then clip or move it.
 */
export function Overlay({ children }: { children: ReactNode }) {
  return typeof document === "undefined" ? null : createPortal(children, document.body);
}

/**
 * A figure that counts up to its value, and from its last value to the next. The real
 * value is what is said to a screen reader and printed where movement is off.
 */
export function CountUp({
  value,
  format,
  seconds = 0.9,
}: {
  value: number;
  format: (value: number) => string;
  seconds?: number;
}) {
  const reduced = useReducedMotion();
  const fixed = still(reduced);
  const [shown, setShown] = useState(0);
  const from = useRef(0);

  useEffect(() => {
    if (fixed) return;
    // A few frames of arithmetic, on the curve EASE_OUT names (ease-out-expo): no
    // animation engine is needed to count.
    const start = from.current;
    const began = performance.now();
    let frame = 0;
    const step = (at: number) => {
      const t = Math.min((at - began) / (seconds * 1000), 1);
      const now = start + (value - start) * (t === 1 ? 1 : 1 - 2 ** (-10 * t));
      from.current = now;
      setShown(now);
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, seconds, fixed]);

  return <>{format(fixed ? value : shown)}</>;
}

/** A clock that ticks: for "up for 4 minutes" that stays true. Null until the page is
    awake in a browser, and for good where movement is switched off. */
export function useNow(everyMs = 1000): number | null {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    if (MotionGlobalConfig.skipAnimations) return;
    const tick = () => setNow(Date.now());
    const first = window.setTimeout(tick, 0);
    const timer = window.setInterval(tick, everyMs);
    return () => {
      window.clearTimeout(first);
      window.clearInterval(timer);
    };
  }, [everyMs]);
  return now;
}
