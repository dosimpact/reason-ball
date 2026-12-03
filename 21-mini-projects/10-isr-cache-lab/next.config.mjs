import { fileURLToPath } from 'node:url'
import { PHASE_PRODUCTION_SERVER } from 'next/constants.js'

export default function config(phase) {
  const shared = phase === PHASE_PRODUCTION_SERVER && process.env.CACHE_MODE === 'shared'

  return {
    turbopack: { root: fileURLToPath(new URL('.', import.meta.url)) },
    ...(shared && {
      cacheHandler: fileURLToPath(new URL('./src/lib/redis-cache.cjs', import.meta.url)),
      cacheMaxMemorySize: 0,
    }),
  }
}
