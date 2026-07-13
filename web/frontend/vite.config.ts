import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    host: "0.0.0.0",
    allowedHosts: ["f9elm2uyjt-5173.cnb.run", "0p9gvfi1i5-5173.cnb.run"],
    proxy: {
      "/api": "http://127.0.0.1:8080"
    }
  }
});
