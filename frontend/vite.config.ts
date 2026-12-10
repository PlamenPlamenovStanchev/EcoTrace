import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  base: '/static/frontend/',
  plugins: [react()],
  build: {
    assetsInlineLimit: 0,
    manifest: 'manifest.json',
    outDir: '../static/frontend',
    emptyOutDir: true,
    rollupOptions: {
      input: 'src/main.tsx',
    },
  },
});
