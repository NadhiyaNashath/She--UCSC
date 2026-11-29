import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vitest/config'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Port 5173 is the origin the backend allows by default (CORS_ORIGINS in project/.env.example).
  server: { port: 5173, strictPort: true },
  test: {
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    // Fixed fictional values: a test run must never use local credentials or reach a real project.
    env: {
      VITE_SUPABASE_URL: 'https://fictional-project.supabase.co',
      VITE_SUPABASE_PUBLISHABLE_KEY: 'sb_publishable_fictional',
      VITE_API_BASE_URL: 'http://api.test',
      // Sample data, whatever a developer's own .env selects; API-mode tests build their source explicitly.
      VITE_DATA_MODE: 'mock',
    },
  },
})
