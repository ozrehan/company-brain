/** @type {import('tailwindcss').Config} */
module.exports = {
  content: ["./app/**/*.{js,ts,jsx,tsx}", "./components/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#111111",
        paper: "#ffffff",
        muted: "#777777",
        line: "#e5e5e5",
        surface: "#fafafa"
      },
      fontFamily: { sans: ["Inter", "system-ui", "sans-serif"] },
      borderRadius: { sm: "6px", md: "8px", lg: "12px", xl: "16px", full: "9999px" }
    }
  },
  plugins: []
};
