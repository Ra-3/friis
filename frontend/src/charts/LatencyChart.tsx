"use client";

import { type CSSProperties, useEffect, useRef, useState } from "react";

/**
 * How long each recent question took, in the order asked, against its target.
 *
 * One series (so no legend: the title names it) drawn as dots, with the target as a
 * labelled line. A dot above the line missed the target: position says it, not
 * colour; the band above the line is shaded so the eye finds it. Each dot has a hit
 * area larger than itself and shows its figures on hover and on keyboard focus, with a
 * line down to the axis; the requests table below the chart holds the same values.
 */
export interface Point {
  id: string;
  at: string; // ISO time
  ms: number;
  label: string; // e.g. the route taken
}

const WIDTH = 640; // until the figure is measured, and where it cannot be
const H = 240;
const PAD = { left: 48, right: 16, top: 20, bottom: 32 };

/** The figure's width in pixels. The chart is drawn at that width and not scaled, so
    12px text is 12px on a phone and on a wide screen alike. */
function useWidth(): [React.RefObject<HTMLElement | null>, number] {
  const ref = useRef<HTMLElement | null>(null);
  const [width, setWidth] = useState(WIDTH);
  useEffect(() => {
    const figure = ref.current;
    if (!figure || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(([entry]) => {
      if (entry && entry.contentRect.width > 0) setWidth(Math.round(entry.contentRect.width));
    });
    watch.observe(figure);
    return () => watch.disconnect();
  }, []);
  return [ref, width];
}

function niceCeiling(value: number): number {
  const steps = [1, 2, 3, 4, 6, 8, 10, 15, 20, 30, 60];
  return steps.find((step) => step >= value) ?? Math.ceil(value / 30) * 30;
}

export function LatencyChart({
  points,
  targetMs,
  onPick,
}: {
  points: Point[];
  targetMs: number;
  onPick?: (id: string) => void;
}) {
  const [hover, setHover] = useState<Point | null>(null);
  const [ref, W] = useWidth();
  if (points.length === 0) {
    return <p className="quiet">No question has been asked since this server started.</p>;
  }
  const inOrder = [...points].reverse(); // the API sends newest first
  const top = niceCeiling(Math.max(targetMs, ...inOrder.map((p) => p.ms)) / 1000);
  const plotW = W - PAD.left - PAD.right;
  const plotH = H - PAD.top - PAD.bottom;
  const x = (index: number) =>
    PAD.left + (inOrder.length === 1 ? plotW / 2 : (index / (inOrder.length - 1)) * plotW);
  const y = (ms: number) => PAD.top + plotH - (ms / 1000 / top) * plotH;
  const ticks = [0, top / 2, top];
  const at = hover ? inOrder.indexOf(hover) : -1;

  return (
    <figure className="chart" ref={ref}>
      <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Seconds each recent question took">
        {ticks.map((tick) => (
          <g key={tick}>
            <line className="chart__grid" x1={PAD.left} x2={W - PAD.right} y1={y(tick * 1000)} y2={y(tick * 1000)} />
            <text className="chart__tick" x={PAD.left - 8} y={y(tick * 1000) + 4} textAnchor="end">
              {tick} s
            </text>
          </g>
        ))}
        <rect
          className="chart__over"
          x={PAD.left}
          y={PAD.top}
          width={Math.max(plotW, 0)}
          height={Math.max(y(targetMs) - PAD.top, 0)}
        />
        <line className="chart__target" x1={PAD.left} x2={W - PAD.right} y1={y(targetMs)} y2={y(targetMs)} />
        <text className="chart__target-label" x={W - PAD.right} y={y(targetMs) - 6} textAnchor="end">
          {targetMs / 1000} s target
        </text>
        <text className="chart__tick" x={PAD.left} y={H - 8}>
          oldest
        </text>
        <text className="chart__tick" x={W - PAD.right} y={H - 8} textAnchor="end">
          newest
        </text>
        {hover && <line className="chart__cross" x1={x(at)} x2={x(at)} y1={y(hover.ms)} y2={PAD.top + plotH} />}
        {inOrder.map((point, index) => (
          <g
            key={point.id}
            className="chart__point"
            style={{ "--i": Math.min(index, 40) } as CSSProperties}
            tabIndex={0}
            role="button"
            aria-label={`${point.label}, ${(point.ms / 1000).toFixed(2)} seconds`}
            onPointerEnter={() => setHover(point)}
            onPointerLeave={() => setHover(null)}
            onFocus={() => setHover(point)}
            onBlur={() => setHover(null)}
            onClick={() => onPick?.(point.id)}
            onKeyDown={(event) => event.key === "Enter" && onPick?.(point.id)}
          >
            <circle className="chart__hit" cx={x(index)} cy={y(point.ms)} r={12} />
            <circle
              className={`chart__dot${hover === point ? " chart__dot--on" : ""}`}
              cx={x(index)}
              cy={y(point.ms)}
              r={4.5}
            />
          </g>
        ))}
      </svg>
      {hover && (
        <div
          className="chart__tip"
          role="status"
          style={{ left: `${(x(at) / W) * 100}%`, top: `${(y(hover.ms) / H) * 100}%` }}
        >
          <strong>{(hover.ms / 1000).toFixed(2)} s</strong>
          <span>{hover.label}</span>
          <span>{new Date(hover.at).toLocaleTimeString()}</span>
        </div>
      )}
    </figure>
  );
}
