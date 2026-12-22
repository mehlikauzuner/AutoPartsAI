import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Geliştirme sırasında API isteklerini FastAPI sunucusuna yönlendirir (CORS gerekmez).
const API = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/parts": API,
      "/vehicles": API,
      "/health": API,
      "/bulbs": API,
      "/registrations": API,
      "/pricing": API,
      "/warehouse": API,
    },
  },
});
