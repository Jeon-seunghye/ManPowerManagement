import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
export default defineConfig({
  plugins: [react()],
  server: {
    fs: {
      deny: ['.env', '.env.*', '*.{crt,pem}', '**/.git/**', '**/data/**', '**/backend/**', '**/*.db*', '**/*.sqlite*'],
    },
    proxy: {
      '^(/v2/preview/[^/]+)?/api/': {
        target: 'http://127.0.0.1:8000',
        rewrite: (p) => p.replace(/^\/v2\/preview\/[^/]+/, ''),
      },
    },
  },
})
