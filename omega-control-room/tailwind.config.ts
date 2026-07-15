import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#1f2937",
        panel: "#f7f5ef",
        line: "#d8d2c4",
        accent: "#2563eb"
      }
    }
  },
  plugins: []
};

export default config;
