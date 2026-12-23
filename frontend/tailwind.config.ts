import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        navy: {
          950: "#071426",
          900: "#0b1f3a",
          800: "#122c50",
          700: "#1d4272",
        },
        brand: {
          600: "#1d4ed8",
          500: "#2563eb",
          400: "#3b82f6",
          100: "#dbeafe",
          50: "#eff6ff",
        },
      },
      fontFamily: {
        sans: ["var(--font-inter)", "system-ui", "-apple-system", "sans-serif"],
      },
      boxShadow: {
        card: "0 1px 3px rgba(11, 31, 58, 0.06), 0 1px 2px rgba(11, 31, 58, 0.04)",
        elevated: "0 10px 30px -10px rgba(11, 31, 58, 0.12)",
      },
    },
  },
  plugins: [],
};

export default config;
