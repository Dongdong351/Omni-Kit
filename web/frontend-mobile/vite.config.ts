import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

// operator 전용 모바일 프런트엔드.
// 데스크톱 프런트엔드(web/frontend, port 5173) 와 별개 빌드.
// 동일 백엔드(localhost:8080) 를 /api · /auth · /ws 프록시로 공유.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5174,
    proxy: {
      '/api': 'http://localhost:8080',
      '/auth': 'http://localhost:8080',
      '/ws': {
        target: 'http://localhost:8080',
        ws: true,
      },
    },
  },
});
