const { readFileSync } = require('node:fs')
const { SharedCacheControls } = require('next/dist/server/lib/incremental-cache/shared-cache-controls.external.js')
const { getRedis } = require('./redis-client.cjs')
const { encodeCacheValue, decodeCacheValue } = require('./cache-value.cjs')

const ttlSeconds = 7 * 24 * 60 * 60
const cacheControls = new SharedCacheControls({ routes: {}, dynamicRoutes: {} })

module.exports = class RedisCacheHandler {
  constructor() {
    const buildId = readFileSync('.next/BUILD_ID', 'utf8').trim()
    this.prefix = `isr-lab:${buildId}`
  }

  async get(key, ctx) {
    const redis = await getRedis()
    const raw = await redis.get(`${this.prefix}:entry:${key}`)
    if (raw === null) return null

    const entry = JSON.parse(raw, decodeCacheValue)
    const tags = [...new Set([...entry.tags, ...(ctx?.tags ?? []), ...(ctx?.softTags ?? [])])]
    if (tags.length > 0) {
      const invalidatedAt = await redis.mGet(tags.map((tag) => `${this.prefix}:tag:${tag}`))
      if (invalidatedAt.some((time) => time !== null && Number(time) >= entry.lastModified)) {
        return null
      }
    }

    // Next 16.2 defaults an on-demand path to one second until this process learns its TTL.
    if (entry.cacheControl) cacheControls.set(key, entry.cacheControl)
    return entry
  }

  async set(key, value, ctx) {
    const redis = await getRedis()
    // Next's App Router puts implicit path tags in the rendered page headers.
    const header = value?.headers?.['x-next-cache-tags']
    const tags = [...new Set([...(ctx?.tags ?? []), ...(typeof header === 'string' ? header.split(',') : [])])]
    await redis.set(
      `${this.prefix}:entry:${key}`,
      JSON.stringify({
        value: encodeCacheValue(value),
        lastModified: Date.now(),
        tags,
        cacheControl: ctx?.cacheControl,
      }),
      { expiration: { type: 'EX', value: ttlSeconds } },
    )
  }

  async revalidateTag(tags) {
    const tagList = [tags].flat()
    if (tagList.length === 0) return

    const redis = await getRedis()
    const transaction = redis.multi()
    const now = String(Date.now())
    for (const tag of tagList) {
      transaction.set(`${this.prefix}:tag:${tag}`, now, {
        expiration: { type: 'EX', value: ttlSeconds },
      })
    }
    await transaction.exec()
  }

  resetRequestCache() {}
}
