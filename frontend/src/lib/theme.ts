/** Colour themes for the formats (decoration only: the format name is always shown too). */
export interface FormatTheme {
  /** Pill/chip: background, text and ring colours (AA contrast). */
  chip: string;
  /** Gradient stops for accents such as card top borders. */
  accent: string;
  /** Soft gradient start for tinted panels. */
  soft: string;
}

const THEMES: Record<string, FormatTheme> = {
  test: {
    chip: "bg-ball-100 text-ball-800 ring-ball-200",
    accent: "from-ball-500 to-ball-700",
    soft: "from-ball-50",
  },
  odi: {
    chip: "bg-sky-100 text-sky-900 ring-sky-200",
    accent: "from-sky-500 to-sky-700",
    soft: "from-sky-50",
  },
  t20i: {
    chip: "bg-sun-100 text-sun-900 ring-sun-200",
    accent: "from-sun-300 to-amber-500",
    soft: "from-sun-50",
  },
  ipl: {
    chip: "bg-violet-100 text-violet-900 ring-violet-200",
    accent: "from-violet-500 to-fuchsia-600",
    soft: "from-violet-50",
  },
};

const NEUTRAL: FormatTheme = {
  chip: "bg-pitch-100 text-pitch-900 ring-pitch-200",
  accent: "from-pitch-500 to-pitch-700",
  soft: "from-pitch-50",
};

export function formatTheme(format: string | null | undefined): FormatTheme {
  return (format && THEMES[format]) || NEUTRAL;
}

/** Stat tile accents, cycled so a row of tiles is colourful but calm. */
export const TILE_ACCENTS = [
  "before:from-pitch-400 before:to-pitch-600",
  "before:from-sky-400 before:to-sky-600",
  "before:from-sun-300 before:to-amber-500",
  "before:from-ball-500 before:to-rose-400",
  "before:from-violet-400 before:to-violet-600",
  "before:from-teal-400 before:to-teal-600",
];
