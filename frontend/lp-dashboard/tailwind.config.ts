import type { Config } from "tailwindcss";

// Receivable design system — light, "money-green" identity.
// Archivo for voice, JetBrains Mono for every number/hash/rate (loaded via
// next/font in layout.tsx as CSS variables). Risk grades use a muted A→E heat
// scale. Source of truth: docs design handoff (Receivable.dc.html).
const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#F6F7F4", // app background
        paper: "#FFFFFF", // cards / surfaces
        ink: "#19211C", // primary text
        slate: "#3A463F", // secondary headings
        muted: "#5B655E", // body / labels
        faint: "#8A938C", // tertiary labels
        faintest: "#A6AEA7", // micro-meta
        line: "#E7EAE4", // hairline borders
        "line-strong": "#DDE1D9",
        canvas2: "#F8F9F6", // slightly warmer panel fill
        green: {
          DEFAULT: "#1E7A52", // primary action
          hover: "#176A47", // darker on hover
          deep: "#155C3D",
          forest: "#103D2C", // bands / NFT art
          forest2: "#0E3826", // LP rail (shared token; LP app uses it)
        },
        verify: "#2E8C8C", // on-chain teal
        // risk heat A→E
        "risk-a": "#1E8E5A",
        "risk-b": "#84A12F",
        "risk-c": "#C9952B",
        "risk-d": "#D2702E",
        "risk-e": "#C13B36",
      },
      fontFamily: {
        sans: ["var(--font-archivo)", "ui-sans-serif", "system-ui", "Helvetica Neue", "Arial", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      borderRadius: {
        xl: "0.875rem",
        "2xl": "1rem",
      },
      boxShadow: {
        card: "0 1px 2px rgba(20,32,24,.05)",
        raise: "0 1px 2px rgba(20,32,24,.05), 0 18px 40px -26px rgba(20,40,28,.3)",
        artboard: "0 1px 2px rgba(20,32,24,.05), 0 30px 60px -38px rgba(20,40,28,.28)",
        btn: "0 6px 16px -8px rgba(20,90,55,.6)",
      },
      keyframes: {
        "fade-in-up": {
          from: { opacity: "0", transform: "translateY(8px)" },
          to: { opacity: "1", transform: "translateY(0)" },
        },
        "rcv-pulse": { "0%,100%": { opacity: "1" }, "50%": { opacity: "0.35" } },
      },
      animation: {
        "fade-in-up": "fade-in-up 0.35s ease-out both",
        "rcv-pulse": "rcv-pulse 2s infinite",
      },
    },
  },
  plugins: [],
};

export default config;
