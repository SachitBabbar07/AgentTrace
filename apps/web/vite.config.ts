import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  build: { license: { fileName: '.vite/bundled-licenses.json' } },
  server: { proxy: { '/api': process.env.AGENTTRACE_DEV_API ?? 'http://127.0.0.1:8000' } },
});
