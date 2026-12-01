import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';
import basicSsl from '@vitejs/plugin-basic-ssl';
import path from 'path';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');

  return {
    base: '/', // 🔥 VERY IMPORTANT FOR NGINX ROOT SERVING

    // `npm run dev:https`: the dev server on https (a local certificate) so phones may open the camera
    // inside the page ("Read a filled form"); on plain http Android opens the camera app and can close
    // the browser for low memory. The normal `npm run dev` is unchanged.
    plugins: [react(), ...(mode === 'https' ? [basicSsl()] : [])],

    resolve: {
      alias: {
        '@': path.resolve(__dirname, './src'),
      },
    },

    server: {
      port: 8001,
      host: true,
      // Admission-form links use <ip>.nip.io (a name that points to this PC) so WhatsApp makes
      // the whole link tappable; Vite 6 blocks unknown host names unless they are listed here.
      allowedHosts: ['.nip.io'],
      proxy: {
        '/api': {
          target: 'http://localhost:5001',
          changeOrigin: true,
          secure: false,
        },
        '/uploads': {
          target: 'http://localhost:5001',
          changeOrigin: true,
          secure: false,
        },
        '/static': {
          target: 'http://localhost:5001',
          changeOrigin: true,
          secure: false,
        },
      },
    },

    build: {
      outDir: 'dist',
      sourcemap: mode === 'development',
      rollupOptions: {
        output: {
          manualChunks: {
            vendor: ['react', 'react-dom', 'axios'],
            ui: ['react-router-dom', 'react-hook-form', 'yup'],
          },
        },
      },
    },

    define: {
      'import.meta.env.VITE_API_URL': JSON.stringify(env.VITE_API_URL || ''),
    },
  };
});
