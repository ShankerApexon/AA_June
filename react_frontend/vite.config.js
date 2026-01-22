import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'
import appConfig from './src/app_config.json'

export default defineConfig({
  plugins: [react()],
  server: {
    host: appConfig.FRONTEND_HOST,
    port: appConfig.FRONTEND_PORT,
    proxy: {
      '/api': {
        target: appConfig.BACKEND_URL.replace('localhost', '127.0.0.1'),
        changeOrigin: true,
      }
    }
  }
})

