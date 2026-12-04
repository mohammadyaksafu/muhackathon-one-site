/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
      colors: {
        ink: { 950: "#0a0e14", 900: "#0d1117", 850: "#11161d", 800: "#161b22", 700: "#1c2230" },
        line: "#243040",
        accent: { DEFAULT: "#7c5cff", soft: "#a371f7" },
        sev1: "#f85149",
        sev2: "#e3b341",
        sev3: "#58a6ff",
        good: "#3fb950",
      },
      boxShadow: {
        glow: "0 0 0 1px rgba(124,92,255,.25), 0 8px 30px -12px rgba(124,92,255,.45)",
      },
      keyframes: {
        "fade-in": { "0%": { opacity: 0, transform: "translateY(4px)" }, "100%": { opacity: 1, transform: "none" } },
        "slide-in": { "0%": { opacity: 0, transform: "translateX(-6px)" }, "100%": { opacity: 1, transform: "none" } },
        pulse2: { "0%,100%": { opacity: 1 }, "50%": { opacity: .4 } },
      },
      animation: {
        "fade-in": "fade-in .25s ease-out",
        "slide-in": "slide-in .2s ease-out",
        pulse2: "pulse2 1.6s ease-in-out infinite",
      },
    },
  },
  plugins: [],
};
