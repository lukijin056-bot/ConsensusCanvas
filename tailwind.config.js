/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: [
          "ui-sans-serif",
          "system-ui",
          "Segoe UI",
          "PingFang SC",
          "Microsoft JhengHei",
          "sans-serif",
        ],
      },
      boxShadow: {
        "glow-cyan": "0 0 20px rgba(34, 211, 238, 0.25), 0 0 40px rgba(34, 211, 238, 0.08)",
        "glow-amber": "0 0 16px rgba(251, 191, 36, 0.2)",
      },
    },
  },
  plugins: [],
};
