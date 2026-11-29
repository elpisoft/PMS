import React from 'react';

/** Line drawings made for Malasakit, each on a 48 x 48 grid. Strokes only; the colour comes from the text colour. */
const DOODLES: React.ReactNode[] = [
  // Stethoscope
  <>
    <path d="M10 6H7v11a9 9 0 0 0 18 0V6h-3" />
    <path d="M16 26v6a10 10 0 0 0 20 0v-5" />
    <circle cx="36" cy="22" r="5" />
    <circle cx="36" cy="22" r="1.2" />
  </>,
  // Syringe
  <g transform="rotate(-45 24 24)">
    <rect x="14" y="19" width="20" height="10" rx="1.5" />
    <path d="M34 24h11M14 24H6M6 18v12M14 15v18M20 19v4M25 19v4M30 19v4" />
  </g>,
  // First aid kit
  <>
    <rect x="5" y="14" width="38" height="28" rx="5" />
    <path d="M17 14v-4a3 3 0 0 1 3-3h8a3 3 0 0 1 3 3v4" />
    <path d="M21 20h6v5h5v6h-5v5h-6v-5h-5v-6h5Z" />
  </>,
  // Wheelchair
  <>
    <circle cx="20" cy="31" r="12" />
    <circle cx="20" cy="31" r="2" />
    <path d="M20 19v10M20 33v10M8 31h10M22 31h10" />
    <path d="M11 7h4l4 18h16l5 11h4M18 17h12" />
    <circle cx="37" cy="41" r="3" />
  </>,
  // Capsule
  <g transform="rotate(-40 24 24)">
    <rect x="6" y="16" width="36" height="16" rx="8" />
    <path d="M24 16v16M11 22c1-2 3-2.5 6-2.5" />
  </g>,
  // Crutch
  <g transform="rotate(30 24 24)">
    <rect x="15" y="3" width="18" height="6" rx="3" />
    <path d="M18 9l4 24M30 9l-4 24M20.5 22h7M22 33h4M24 33v10M21 44h6" />
  </g>,
  // Thermometer
  <g transform="rotate(45 24 24)">
    <path d="M20 8a4 4 0 0 1 8 0v22a8 8 0 1 1-8 0Z" />
    <circle cx="24" cy="36.5" r="3" />
    <path d="M24 33.5V15M28 13h-3M28 19h-3M28 25h-3" />
  </g>,
  // Blood pressure cuff
  <>
    <rect x="4" y="10" width="17" height="23" rx="4" />
    <path d="M4 17h17M4 26h17M21 23c7 0 3-11 9-11" />
    <circle cx="36" cy="12" r="6.5" />
    <path d="M36 12l3-3M12 33c0 11 15 12 21 5" />
    <ellipse cx="37" cy="32" rx="5" ry="7" transform="rotate(30 37 32)" />
  </>,
  // Bandage
  <g transform="rotate(-45 24 24)">
    <rect x="3" y="16" width="42" height="16" rx="8" />
    <path d="M16 16v16M32 16v16M21 21h.01M27 21h.01M21 27h.01M27 27h.01" />
  </g>,
  // Hospital bed
  <>
    <path d="M5 11v30M43 24v17M5 27h38M5 33h38" />
    <rect x="9" y="20" width="10" height="7" rx="3.5" />
    <path d="M22 27v-5h16a5 5 0 0 1 5 5" />
  </>,
  // Medicine bottle
  <>
    <rect x="15" y="5" width="18" height="8" rx="2" />
    <path d="M16 13v3c-3 1-4 3-4 6v18a3 3 0 0 0 3 3h18a3 3 0 0 0 3-3V22c0-3-1-5-4-6v-3" />
    <path d="M12 24h24M12 37h24M24 27.5v6M21 30.5h6" />
  </>,
  // Face mask
  <>
    <path d="M12 16c8-5 16-5 24 0v14c-8 8-16 8-24 0Z" />
    <path d="M17 19.5c5-2 9-2 14 0M17 25c5-2 9-2 14 0M17 30.5c5-2 9-2 14 0" />
    <path d="M12 18C3 16 3 31 12 29M36 18c9-2 9 13 0 11" />
  </>,
  // Weighing scale
  <>
    <rect x="7" y="7" width="34" height="35" rx="7" />
    <path d="M14 22c1-11 19-11 20 0ZM24 22l3-6M13 45h5M30 45h5" />
  </>,
  // Dropper bottle
  <>
    <path d="M20 15V9c0-3 1-5 4-5s4 2 4 5v6" />
    <rect x="17" y="15" width="14" height="6" rx="1" />
    <path d="M18 21c-4 2-5 4-5 8v12a3 3 0 0 0 3 3h16a3 3 0 0 0 3-3V29c0-4-1-6-5-8" />
    <path d="M24 28c-3 4-4 5-4 7a4 4 0 0 0 8 0c0-2-1-3-4-7Z" />
  </>,
  // Stretcher
  <>
    <rect x="6" y="17" width="36" height="7" rx="3.5" />
    <path d="M10 17c0-6 9-7 12 0M13 24l21 13M35 24L14 37M4 14l3 5" />
    <circle cx="13" cy="40" r="3" />
    <circle cx="35" cy="40" r="3" />
  </>,
];

/** Two drawings at each side, so the short name in the middle stays clear. */
const SPOTS = [
  'left-2 top-1.5 h-10 w-10 -rotate-12',
  'left-9 bottom-1 h-8 w-8 rotate-12',
  'right-9 top-1 h-8 w-8 rotate-6',
  'right-2 bottom-1.5 h-10 w-10 -rotate-6',
];
/** Steps through the drawings so that one card never repeats one. */
const STEPS = [0, 4, 7, 11];

/**
 * Decorative clinical doodles behind a card's short name. `seed` (the measure code) picks which drawings a card gets,
 * so neighbouring cards differ and a card always looks the same.
 */
export const ClinicalDoodles: React.FC<{ seed: string }> = ({ seed }) => {
  const start = [...seed].reduce((sum, ch) => (sum * 31 + ch.charCodeAt(0)) % 9973, 0);
  return (
    <span aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      {SPOTS.map((spot, i) => (
        <svg
          key={spot}
          viewBox="0 0 48 48"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          focusable="false"
          className={`absolute ${spot}`}
        >
          {DOODLES[(start + STEPS[i]) % DOODLES.length]}
        </svg>
      ))}
    </span>
  );
};
