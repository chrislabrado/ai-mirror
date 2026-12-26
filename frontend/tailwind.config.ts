import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: "#F2F4F7",
        ink: "#141923",
        cobalt: "#1D4ED8",
        ochre: "#B45309",
      },
      fontFamily: {
        sans: ["Instrument Sans", "sans-serif"],
        serif: ["Source Serif 4", "Newsreader", "serif"],
        mono: ["JetBrains Mono", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
