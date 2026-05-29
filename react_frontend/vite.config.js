import react from '@vitejs/plugin-react'
import path from 'path'
import { defineConfig } from 'vite'
import appConfig from './src/app_config.json'

export default defineConfig({
  plugins: [react()],
  envDir: path.resolve(__dirname, '..'),
  envPrefix: ['VITE_', 'REACT_APP_', 'BACKEND_', 'FRONTEND_', 'LOGGING_'],
  server: {
    host: appConfig.FRONTEND_HOST,
    port: appConfig.FRONTEND_PORT,
    proxy: {
      '/api': {
        target: appConfig.BACKEND_URL.replace('localhost', '127.0.0.1'),
        changeOrigin: true,
      },
      '/jira-config': {
        target: appConfig.BACKEND_URL.replace('localhost', '127.0.0.1'),
        changeOrigin: true,
      },
      '/enhanced-jira': {
        target: appConfig.BACKEND_URL.replace('localhost', '127.0.0.1'),
        changeOrigin: true,
      },
      '/system-settings': {
        target: appConfig.BACKEND_URL.replace('localhost', '127.0.0.1'),
        changeOrigin: true,
      },
      '/parivartak': {
        target: appConfig.BACKEND_URL.replace('localhost', '127.0.0.1'),
        changeOrigin: true,
      },
      '/parivartak-api': {
        target: appConfig.BACKEND_URL.replace('localhost', '127.0.0.1'),
        changeOrigin: true,
      }
    }
  }
})

