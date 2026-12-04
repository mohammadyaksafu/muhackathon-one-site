/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter Variable"', "Inter", "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono Variable"', "ui-monospace", "SFMono-Regular", "Consolas", "monospace"],
      },
      colors: {
        ink: {
          950: "#070a10", 900: "#0b0f17", 850: "#0f141e", 800: "#141a26",
          750: "#1a2130", 700: "#212a3d", 600: "#2b3650",
        },
        line: "#263145",
        glass: "rgba(255,255,255,0.03)",
        accent: { DEFAULT: "#8b5cf6", soft: "#a78bfa", deep: "#6d28d9", cyan: "#22d3ee" },
        sev1: "#fb5a68", sev2: "#f0b429", sev3: "#5aa9ff", good: "#34d399",
      },
      borderRadius: { xl2: "1.1rem" },
      boxShadow: {
        card: "0 1px 0 0 rgba(255,255,255,.04) inset, 0 12px 40px -24px rgba(0,0,0,.8)",
        glow: "0 0 0 1px rgba(139,92,246,.35), 0 10px 40px -10px rgba(139,92,246,.45)",
        sev1: "0 0 24px -6px rgba(251,90,104,.5)",
      },
      backgroundImage: {
        "accent-grad": "linear-gradient(135deg,#8b5cf6,#6d28d9)",
        "sheen": "linear-gradient(180deg,rgba(255,255,255,.06),rgba(255,255,255,0))",
      },
      keyframes: {
        float: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-14px)" } },
        shimmer: { "100%": { transform: "translateX(100%)" } },
        ring: { "0%": { boxShadow: "0 0 0 0 rgba(139,92,246,.5)" }, "100%": { boxShadow: "0 0 0 12px rgba(139,92,246,0)" } },
      },
      animation: {
        float: "float 9s ease-in-out infinite",
        shimmer: "shimmer 1.6s infinite",
        ring: "ring 1.8s ease-out infinite",
      },
    },
  },
  plugins: [],
};
