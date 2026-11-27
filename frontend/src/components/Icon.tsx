/** The line icons the interface uses, drawn inline so nothing is downloaded. */
const PATHS = {
  ask: "M4 5h16v11H9l-5 4V5z",
  queue: "M9 11l3 3 8-8M20 12v7H4V5h11",
  operations: "M3 12h4l3-8 4 16 3-8h4",
  admin: "M4 6h9M17 6h3M4 12h3M11 12h9M4 18h11M19 18h1M15 4v4M9 10v4M17 16v4",
  status: "M4 6h16v5H4zM4 13h16v5H4zM8 8.5h.01M8 15.5h.01",
  sun: "M12 4V2M12 22v-2M4 12H2M22 12h-2M6 6L4.5 4.5M19.5 19.5L18 18M6 18l-1.5 1.5M19.5 4.5L18 6M16 12a4 4 0 1 1-8 0 4 4 0 0 1 8 0z",
  moon: "M20 14.5A8 8 0 0 1 9.5 4 8 8 0 1 0 20 14.5z",
  monitor: "M4 5h16v11H4zM9 20h6M12 16v4",
  copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  external: "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
  send: "M4 12l16-8-6 16-3-7-7-1z",
  question: "M8.4 9a3.6 3.6 0 1 1 5.7 2.9c-1.2.9-2.1 1.7-2.1 3.3M12 18.9v.01",
  close: "M6 6l12 12M18 6L6 18",
  refresh: "M20 11a8 8 0 1 0 1 5M20 4v7h-7",
  plus: "M12 5v14M5 12h14",
  minus: "M6 12h12",
  check: "M5 12l5 5 9-10",
  person: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 20a8 8 0 0 1 16 0",
  block: "M5 5l14 14M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18z",
  lock: "M6 11h12v9H6zM9 11V8a3 3 0 0 1 6 0v3",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  chevron: "M9 6l6 6-6 6",
  down: "M6 9l6 6 6-6",
  arrow: "M5 12h14M13 6l6 6-6 6",
  spark: "M12 3c.6 4.6 2.4 6.4 7 7-4.6.6-6.4 2.4-7 7-.6-4.6-2.4-6.4-7-7 4.6-.6 6.4-2.4 7-7z",
  code: "M8 7l-5 5 5 5M16 7l5 5-5 5M14 4l-4 16",
  clock: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3 2",
  database:
    "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v6c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12v6c0 1.7 3.6 3 8 3s8-1.3 8-3v-6",
  doc: "M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6",
  shield: "M12 3l8 3v6c0 4.5-3.2 8-8 9-4.8-1-8-4.5-8-9V6l8-3z",
  bolt: "M13 3L5 14h6l-1 7 8-11h-6l1-7z",
  info: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 11v6M12 7.5v.01",
  warning: "M12 4l9 16H3L12 4zM12 10v4M12 17v.01",
  logout: "M10 5H5v14h5M15 8l4 4-4 4M19 12H9",
  layers: "M12 3l9 5-9 5-9-5 9-5zM3 12l9 5 9-5M3 16l9 5 9-5",
  key: "M15 8a3 3 0 1 1-6 0 3 3 0 0 1 6 0zM12 11v10M12 17h3M12 20.5h2",
  tool: "M15 4a5 5 0 0 0-4.6 6.9L4 17.3V20h2.7l6.4-6.4A5 5 0 0 0 20 9l-3 3-3-1-1-3 3-3a5 5 0 0 0-1-1z",
  graph:
    "M6 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM18 8a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM12 20a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7 7.8l4 8.4M17 7.8l-4 8.4M8 6h8",
  table: "M4 5h16v14H4zM4 10h16M4 15h16M10 5v14",
  flag: "M5 21V4h11l-2 4 2 4H5",
  pause: "M8 5v14M16 5v14",
  play: "M7 5l12 7-12 7V5z",
  enter: "M20 5v7a3 3 0 0 1-3 3H5M9 11l-4 4 4 4",
  quote: "M5 17v-5a5 5 0 0 1 5-5M14 17v-5a5 5 0 0 1 5-5M5 12h4v5H5zM14 12h4v5h-4z",
} as const;

export type IconName = keyof typeof PATHS;

export function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return (
    <svg
      className="icon"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}

/** FRIIS's mark: an F whose strokes end in nodes, as its agents do. */
export function Mark({ size = 28 }: { size?: number }) {
  return (
    <svg className="mark" width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <defs>
        <linearGradient id="mark-fill" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="var(--cta-a)" />
          <stop offset="1" stopColor="var(--cta-b)" />
        </linearGradient>
      </defs>
      <rect width="32" height="32" rx="9" fill="url(#mark-fill)" />
      <path
        className="mark__strokes"
        d="M11 23.5V9h10.5M11 16h7.5"
        fill="none"
        stroke="#fff"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle className="mark__node" cx="21.5" cy="9" r="2.5" fill="#fff" />
      <circle className="mark__node" cx="18.5" cy="16" r="2.5" fill="#fff" />
      <circle className="mark__node" cx="11" cy="23.5" r="2.5" fill="#fff" />
    </svg>
  );
}
