import { performance } from 'node:perf_hooks'
import { productPath } from './product.mjs'

export async function probeProduct(baseUrl, instance, { path = productPath() } = {}) {
  const start = performance.now()
  const response = await fetch(new URL(path, baseUrl), {
    cache: 'no-store',
    signal: AbortSignal.timeout(8000),
  })
  if (!response.ok) throw new Error(`Instance ${instance} returned HTTP ${response.status} for ${path}`)

  const reader = response.body.getReader()
  const first = await reader.read()
  const firstByteMs = performance.now() - start
  const decoder = new TextDecoder()
  const firstChunk = first.done ? '' : decoder.decode(first.value, { stream: true })
  let html = firstChunk
  for (let chunk = await reader.read(); !chunk.done; chunk = await reader.read()) {
    html += decoder.decode(chunk.value, { stream: true })
  }
  html += decoder.decode()
  const completeMs = performance.now() - start
  const price = html.match(/data-price="(\d+)"/)?.[1]
  const renderedBy = html.match(/data-rendered-by="([AB])"/)?.[1]
  const renderId = html.match(/data-render-id="([a-f0-9-]+)"/)?.[1]
  if (!price || !renderedBy || !renderId || !html.includes('<h1>')) {
    throw new Error(`Instance ${instance} did not return complete product HTML for ${path}`)
  }

  return {
    instance,
    price: Number(price),
    renderedBy,
    renderId,
    cache: response.headers.get('x-nextjs-cache'),
    firstByteMs,
    completeMs,
    shellFirst: firstChunk.includes('data-loading-product') && !firstChunk.includes('data-price='),
  }
}
