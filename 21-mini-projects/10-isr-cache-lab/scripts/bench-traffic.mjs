import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { writeFile } from 'node:fs/promises'
import { performance } from 'node:perf_hooks'
import { parseArgs } from 'node:util'
import { catalog, parts, productsBySku } from '../src/lib/catalog.mjs'
import { probeProduct } from '../src/lib/probe.mjs'
import { productPath } from '../src/lib/product.mjs'
import { concurrency, expectedPrice, firstSeed, makeTraffic, mutations, repetitions, trafficMix } from '../fixtures/workload.mjs'
import { compose } from './compose.mjs'
import { summarize } from './traffic-metrics.mjs'

const { values: options } = parseArgs({ options: { output: { type: 'string' } } })
const project = `isr-traffic-${randomUUID().slice(0, 8)}`
const env = { ...process.env, LAB_PORT_A: '0', LAB_PORT_B: '0', CACHE_MODE: 'local' }
const modes = ['ssr', 'local', 'shared']
const run = (args, capture) => compose(['-p', project, ...args], env, capture)

function readOriginCounters() {
  return JSON.parse(run([
    'exec', '-T', 'origin', 'node', '-e',
    "fetch('http://127.0.0.1:4100/stats').then(r => r.json()).then(data => console.log(JSON.stringify(data)))",
  ], true))
}

async function changePrice(a, mutation) {
  const response = await fetch(new URL('/api/lab', a), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(mutation),
    signal: AbortSignal.timeout(8000),
  })
  assert.equal(response.status, 200)
  assert.deepEqual(await response.json(), { price: mutation.price, invalidatedBy: 'A' })
}

async function measure(work) {
  const before = readOriginCounters()
  const start = performance.now()
  const rows = await work()
  const elapsedMs = performance.now() - start
  const after = readOriginCounters()
  const reads = Object.fromEntries(parts.map((part) => [part, after[part] - before[part]]))
  return { rows, metrics: summarize(rows, reads, elapsedMs) }
}

async function inBatches(items, perform) {
  const results = []
  for (let index = 0; index < items.length; index += concurrency) {
    results.push(...await Promise.all(items.slice(index, index + concurrency).map(perform)))
  }
  return results
}

async function benchmark(mode, seed) {
  env.CACHE_MODE = mode === 'shared' ? 'shared' : 'local'
  run(['up', '--force-recreate', '--no-build', '--wait', '--wait-timeout', '90'])
  const urls = Object.fromEntries(['A', 'B'].map((instance) =>
    [instance, `http://${run(['port', `app-${instance.toLowerCase()}`, '3000'], true)}`],
  ))
  const changed = new Map()
  const observe = async ({ sku, instance }) => {
    const path = mode === 'ssr' ? `/ssr/${sku}` : productPath(sku)
    const result = await probeProduct(urls[instance], instance, { path })
    const original = productsBySku.get(sku).price
    const expected = expectedPrice(sku, changed)
    const required = mode === 'local' && instance === 'B' ? original : expected
    assert.equal(result.price, required, `${mode} ${instance} ${sku}`)
    return { ...result, sku, expectedPrice: expected }
  }

  const cold = await measure(async () => {
    const pairs = []
    for (const { sku } of catalog) {
      pairs.push(await observe({ sku, instance: 'A' }), await observe({ sku, instance: 'B' }))
    }
    return pairs
  })
  const warm = await measure(() => inBatches(makeTraffic(seed), observe))

  for (const mutation of mutations) {
    await changePrice(urls.A, mutation)
    changed.set(mutation.sku, mutation.price)
  }

  const firstAfterUpdate = await measure(async () => {
    const pairs = []
    for (const { sku } of mutations) {
      pairs.push(await observe({ sku, instance: 'B' }), await observe({ sku, instance: 'A' }))
    }
    return pairs
  })
  const postUpdate = await measure(() => inBatches(makeTraffic(seed + 101), observe))

  if (mode === 'ssr') {
    assert.ok(warm.metrics.shellFirst > 0, 'Streaming SSR must show a shell before the product')
    for (const phase of [cold, warm, firstAfterUpdate, postUpdate]) {
      assert.equal(phase.metrics.originReads, phase.metrics.requests * parts.length)
    }
  } else {
    const copies = mode === 'shared' ? 1 : 2
    assert.equal(cold.metrics.originReads, catalog.length * parts.length * copies)
    assert.equal(firstAfterUpdate.metrics.originReads, mutations.length * parts.length)
    for (const phase of [warm, postUpdate]) {
      assert.equal(phase.metrics.originReads, 0, `${mode}: unexpected origin reads after warmup`)
      assert.equal(phase.metrics.cacheStatuses.HIT, phase.metrics.requests, JSON.stringify(phase.metrics))
    }
  }

  const updates = mutations.map(({ sku }, index) => {
    const [b, a] = firstAfterUpdate.rows.slice(index * 2, index * 2 + 2)
    return {
      sku,
      oldPrice: productsBySku.get(sku).price,
      newPrice: a.expectedPrice,
      firstB: { price: b.price, cache: b.cache, renderedBy: b.renderedBy },
      nextA: { price: a.price, cache: a.cache, renderedBy: a.renderedBy },
      sameRender: a.renderId === b.renderId,
    }
  })
  const phases = {
    cold: cold.metrics,
    warm: warm.metrics,
    firstAfterUpdate: firstAfterUpdate.metrics,
    postUpdate: postUpdate.metrics,
  }
  console.log(JSON.stringify({ mode, seed, originReads: Object.values(phases).map((phase) => phase.originReads), stale: postUpdate.metrics.stale }))
  return { mode, seed, phases, updates }
}

const results = []
try {
  run(['build', 'app-a'])
  for (let round = 0; round < repetitions; round++) {
    for (const mode of [...modes.slice(round), ...modes.slice(0, round)]) {
      results.push(await benchmark(mode, firstSeed + round))
    }
  }
  const output = {
    node: process.version,
    platform: process.platform,
    arch: process.arch,
    repetitions,
    concurrency,
    trafficMix,
    catalogSize: catalog.length,
    mutations,
    results,
  }
  if (options.output) await writeFile(options.output, JSON.stringify(output, null, 2) + '\n')
  else console.log(JSON.stringify(output, null, 2))
} catch (error) {
  try {
    run(['logs', '--tail', '40'])
  } catch (logsError) {
    console.error(logsError.message)
  }
  throw error
} finally {
  run(['down', '--volumes', '--rmi', 'local'])
}
