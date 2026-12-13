import { federation } from '@module-federation/vite';
import react from '@vitejs/plugin-react';
import { defineConfig, loadEnv } from 'vite';

export default defineConfig(({ mode }) => {
  const env = { ...loadEnv(mode, process.cwd(), ''), ...process.env };
  const port = Number(env.PORT ?? 2984);
  return {
    define: { __REMOTE_PORT__: JSON.stringify(port) },
    server: {
      port,
      strictPort: true,
    },
    preview: {
      port,
      strictPort: true,
    },
    plugins: [
      react(),
      federation({
        name: 'template',
        filename: 'remoteEntry.js',
        dts: false,
        shared: {},
        exposes: {
          './mount': '/src/mount.tsx',
        },
      }),
    ],
  };
});
