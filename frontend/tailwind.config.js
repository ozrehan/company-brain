/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{js,ts,jsx,tsx}", "./components/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        // Glean design tokens, extracted from the real Glean homepage source
        // (~/workspace/user/files/pasted-text-1aba115f.txt, Webflow, published
        // 2026-12-05). Primary blue #343CED / #535BFF, lime accent #D8FD49,
        // near-black #1F1F1F, warm grey #e1dfd7. No Glean text, logos,
        // images or scripts are used — tokens only.
        ink: "#1F1F1F",
        paper: "#ffffff",
        muted: "#6b6b6b",
        line: "#e1dfd7",
        surface: "#faf9f6",
        brand: "#343CED",
        brandLight: "#535BFF",
        lime: "#D8FD49",
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        serif: ["\"PT Serif\"", "Georgia", "serif"],
        mono: ["\"DM Mono\"", "ui-monospace", "monospace"],
      },
      borderRadius: { sm: "6px", md: "8px", lg: "12px", xl: "16px", full: "9999px" },
      boxShadow: {
        // Glean pill-button soft shadow, deepening on hover.
        soft: "0 1px 2px rgba(31,31,31,0.06), 0 4px 12px rgba(31,31,31,0.06)",
        lift: "0 2px 4px rgba(31,31,31,0.08), 0 10px 24px rgba(52,60,237,0.14)",
      },
    },
  },
  plugins: [],
};
