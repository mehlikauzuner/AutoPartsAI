// Sade çizgi ikonlar (24x24, currentColor).
const P = { fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round", strokeLinejoin: "round" };

const paths = {
  starterBattery: <path d="M3 8h18v12H3zM5 8V5h4v3m6 0V5h4v3M6 14h4m-2-2v4m6-2h4" />,
  climate: <path d="M12 2v20M3.3 7l17.4 10M3.3 17L20.7 7M9 4l3 3 3-3M9 20l3-3 3 3M4 10l3-1-1-3m14 8-3 1 1 3M4 14l3 1-1 3m14-8-3-1 1-3" />,
  headlamp: <path d="M11 5Q22 3 22 12t-11 7zM2 9l6-3M2 14l6-3M2 19l6-3" />,
  injector: <path d="M9 3h6v5h3v4h-3l-1 5h-4l-1-5H6V8h3zM12 20v2m-3-2-2 2m8-2 2 2" />,
  glowPlug: <path d="M10 2h4v5l2 2v4H8V9l2-2zM10 13v7a2 2 0 0 0 4 0v-7M8 10h8" />,
  relay: <path d="M4 3h16v13H4zM7 16v5m5-5v5m5-5v5M13 5l-4 5h6l-4 4" />,
  cartridge: <path d="M5 5q7-5 14 0v14q-7 5-14 0zM5 5q7 5 14 0M8 9v8m4-7v8m4-9v8" />,
  caliper: <path d="M17 5a9 9 0 1 0 0 14M17 4h4v16h-4l-2-5V9zM11 10a2 2 0 1 0 0 4 2 2 0 1 0 0-4" />,
  alternator: <path d="M12 4a8 8 0 1 0 0 16 8 8 0 1 0 0-16M12 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6M12 4V2h5m-5 18v2H7M4 12H2m18 0h2M8 8l1 1m6 6 1 1m0-8-1 1m-6 6-1 1" />,
  radiator: <path d="M3 6h18v13H3zM7 6V3h5v3M7 9v7m5-7v7m5-7v7M3 10H1m20 5h2" />,
  sensor: <path d="M3 8h6v8H3zM9 10h4v4H9M16 9q3 3 0 6m3-9q6 6 0 12M3 12H1" />,
  windscreen: <path d="M2 18 5 6q7-3 14 0l3 12q-10-3-20 0M12 16l4-7M8 7l10 5" />,
  timingBelt: <path d="M8 3h7a6 6 0 0 1 6 6l-1 7a6 6 0 0 1-6 5H8a5 5 0 0 1-5-5V8a5 5 0 0 1 5-5zM9 7a2 2 0 1 0 0 4 2 2 0 1 0 0-4M13 14a2 2 0 1 0 0 4 2 2 0 1 0 0-4" />,
  fuelPump: <path d="M3 21V4h11v17M2 21h13M6 7h5v5H6zM14 13h2q2 0 2 2v2a2 2 0 0 0 4 0V9l-4-4m4 6-3-2" />,
  suspension: <path d="M8 3h8M12 3v18M7 6h10L7 10h10L7 14h10L7 18h10M9 21h6" />,
  box: (
    <>
      <path d="M3 7.5L12 3l9 4.5v9L12 21l-9-4.5v-9z" />
      <path d="M3 7.5L12 12l9-4.5M12 12v9" />
    </>
  ),
  filter: <path d="M4 5h16l-6 7v6l-4 2v-8L4 5z" />,
  brake: (
    <>
      <circle cx="12" cy="12" r="8" />
      <circle cx="12" cy="12" r="2.5" />
      <path d="M12 4v2M12 18v2M4 12h2M18 12h2" />
    </>
  ),
  steering: (
    <>
      <circle cx="12" cy="12" r="8" />
      <circle cx="12" cy="12" r="2" />
      <path d="M12 14v6M10.3 11L4.5 9.5M13.7 11l5.8-1.5" />
    </>
  ),
  wiper: <path d="M4 18c3-8 13-12 16-12M6 18l14-12M5 18h3" />,
  bulb: (
    <>
      <path d="M9 18h6M10 21h4" />
      <path d="M12 3a6 6 0 00-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0012 3z" />
    </>
  ),
  car: (
    <>
      <path d="M5 16l1.5-5.5A2 2 0 018.4 9h7.2a2 2 0 011.9 1.5L19 16" />
      <path d="M4 16h16v3H4z" />
      <circle cx="7.5" cy="17.5" r=".5" />
      <circle cx="16.5" cy="17.5" r=".5" />
    </>
  ),
  plus: <path d="M12 5v14M5 12h14" />,
  send: <path d="M5 12h13M13 6l6 6-6 6" />,
  image: (
    <>
      <rect x="3" y="5" width="18" height="14" rx="2" />
      <circle cx="9" cy="10" r="1.5" />
      <path d="M21 16l-5-5-8 8" />
    </>
  ),
  sliders: <path d="M4 7h10M18 7h2M4 17h4M12 17h8M14 5v4M8 15v4" />,
  copy: (
    <>
      <rect x="8" y="8" width="12" height="12" rx="2" />
      <path d="M16 8V6a2 2 0 00-2-2H6a2 2 0 00-2 2v8a2 2 0 002 2h2" />
    </>
  ),
  check: <path d="M5 12l5 5 9-10" />,
  chevron: <path d="M9 6l6 6-6 6" />,
  nut: <><path d="M12 2 21 7v10l-9 5-9-5V7Z" /><circle cx="12" cy="12" r="4" /></>,
  search: <><circle cx="10" cy="10" r="7" /><path d="m15 15 6 6" /></>,
  upload: <path d="M12 16V3m-5 5 5-5 5 5M4 15v5h16v-5" />,
  battery: (
    <>
      <rect x="3" y="7" width="18" height="12" rx="2" />
      <path d="M7 7V5h3v2M14 7V5h3v2M7 13h3M15.5 11.5v3M14 13h3" />
    </>
  ),
  x: <path d="M6 6l12 12M18 6L6 18" />,
  trash: <path d="M4 7h16M10 11v6m4-6v6M6 7l1 14h10l1-14M9 7V4h6v3" />,
  tag: <path d="M3 12V4h8l10 10-8 8L3 12zM7.5 7.5h.01" />,
  print: <path d="M7 9V3h10v6M7 17H4v-7h16v7h-3M7 14h10v7H7z" />,
  refresh: <path d="M20 11A8 8 0 006 5.3L4 8M4 3v5h5M4 13a8 8 0 0014 5.7l2-2.7M20 21v-5h-5" />,
  swap: <path d="M4 8h13l-3-3M20 16H7l3 3" />,
  chart: <path d="M4 20V10M10 20V4M16 20v-7M22 20H2" />,
  list: <path d="M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01" />,
  external: <path d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1h5" />,
};

export default function Icon({ name, size = 20, className = "" }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" className={className} aria-hidden="true" {...P}>
      {paths[name]}
    </svg>
  );
}
