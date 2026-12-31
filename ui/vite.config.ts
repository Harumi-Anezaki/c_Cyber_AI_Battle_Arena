import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

const ARENA = 'http://127.0.0.1:8700'

export default defineConfig({
  plugins: [react()],
  build: {
    assetsInlineLimit: 0, // 小さい書体を data: で埋め込むと、CSP（default-src 'self'）に止められる
    chunkSizeWarningLimit: 800, // 3D の部品（three）は後から読む
  },
  server: {
    host: '127.0.0.1',
    port: 5173,
    // 開発中は、起動中のアリーナ（python scripts/arena.py up --native）へ取り次ぐ
    proxy: {
      '/api': { target: ARENA, changeOrigin: true, headers: { origin: ARENA } },
    },
  },
})
