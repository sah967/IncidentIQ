import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/incidents': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        secure: false,
      },
      '/assistant': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        secure: false,
      },
      '/runbooks': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        secure: false,
      },
      '/health': {
        target: 'http://localhost:8000',
        changeOrigin: true,
        secure: false,
      },
    },
  },
});
