/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter Variable"', "Inter", '"Noto Sans Bengali"', '"Nirmala UI"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono Variable"', "ui-monospace", "SFMono-Regular", "Consolas", "monospace"],
      },
      colors: {
        ink: {
          950: "#050b08", 900: "#08110d", 850: "#0b1712", 800: "#0f1d17",
          750: "#14261e", 700: "#1a3127", 600: "#244233",
        },
        line: "#1f3a2d",
        glass: "rgba(255,255,255,0.03)",
        accent: { DEFAULT: "#22a565", soft: "#6fdc9f", deep: "#0f6b3d", cyan: "#c5e86c" },
        sev1: "#fb5a68", sev2: "#f0b429", sev3: "#5aa9ff", good: "#34d399",
      },
      borderRadius: { xl2: "1.1rem" },
      boxShadow: {
        card: "0 1px 0 0 rgba(255,255,255,.04) inset, 0 12px 40px -24px rgba(0,0,0,.8)",
        glow: "0 0 0 1px rgba(52,190,120,.38), 0 10px 40px -10px rgba(34,165,101,.5)",
        sev1: "0 0 24px -6px rgba(251,90,104,.5)",
      },
      backgroundImage: {
        "accent-grad": "linear-gradient(135deg,#2bb673,#0f6b3d)",
        "sheen": "linear-gradient(180deg,rgba(255,255,255,.06),rgba(255,255,255,0))",
      },
      keyframes: {
        float: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-14px)" } },
        shimmer: { "100%": { transform: "translateX(100%)" } },
        ring: { "0%": { boxShadow: "0 0 0 0 rgba(52,211,153,.55)" }, "100%": { boxShadow: "0 0 0 10px rgba(52,211,153,0)" } },
        pulse2: { "0%,100%": { opacity: "1" }, "50%": { opacity: ".45" } },
        beam: { "0%": { transform: "translateX(-100%)" }, "100%": { transform: "translateX(300%)" } },
        spin: { to: { transform: "rotate(360deg)" } },
        gradient: { "0%,100%": { backgroundPosition: "0% 50%" }, "50%": { backgroundPosition: "100% 50%" } },
      },
      animation: {
        float: "float 9s ease-in-out infinite",
        shimmer: "shimmer 1.6s infinite",
        ring: "ring 1.8s ease-out infinite",
        pulse2: "pulse2 1s ease-in-out infinite",
        beam: "beam 2.2s ease-in-out infinite",
        gradient: "gradient 8s ease infinite",
      },
    },
  },
  plugins: [],
};
