import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// Dev: 5124 -> backend 8124. Test: FRONTEND_PORT=6124 BACKEND_URL=http://127.0.0.1:9124.
const port = Number(process.env.FRONTEND_PORT || 5124);
const backend = process.env.BACKEND_URL || 'http://127.0.0.1:8124';

export default defineConfig({
  plugins: [react()],
  server: { host: '127.0.0.1', port, strictPort: true, proxy: { '/api': { target: backend, changeOrigin: false } } },
  preview: { host: '127.0.0.1', port, strictPort: true, proxy: { '/api': { target: backend, changeOrigin: false } } },
  // three.js (523 kB raw / 129 kB gzip) is a lazy chunk loaded only by the operator hero visual when WebGL
  // is available and reduced motion is off; it never sits in the entry bundle or on the public register page.
  build: { chunkSizeWarningLimit: 560 },
});
