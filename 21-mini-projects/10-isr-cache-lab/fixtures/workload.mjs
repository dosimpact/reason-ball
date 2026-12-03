import { catalog, productsBySku } from '../src/lib/catalog.mjs'

export const concurrency = 8
export const repetitions = 3
export const firstSeed = 20261124
export const trafficMix = { hot: 300, regular: 80, tail: 20 }

export const mutations = [
  { sku: 'coffee', price: 15000 },
  { sku: 'cold-brew', price: 13200 },
  { sku: 'decaf', price: 18600 },
  { sku: 'single-origin-01', price: 11900 },
]

export function makeTraffic(seed) {
  const skus = Object.entries(trafficMix).flatMap(([tier, count]) => {
    const pool = catalog.filter((product) => product.tier === tier)
    return Array.from({ length: count }, (_, index) => pool[(index + seed) % pool.length].sku)
  })

  // Seeded Fisher–Yates gives each mode exactly the same shuffle for its round.
  let state = seed
  for (let index = skus.length - 1; index > 0; index--) {
    state = (Math.imul(1664525, state) + 1013904223) >>> 0
    const swap = state % (index + 1)
    ;[skus[index], skus[swap]] = [skus[swap], skus[index]]
  }

  const visits = new Map()
  return skus.map((sku, index) => {
    const sequence = visits.get(sku) ?? (index % 2)
    visits.set(sku, sequence + 1)
    return { sku, instance: sequence % 2 === 0 ? 'A' : 'B' }
  })
}

export function expectedPrice(sku, changed) {
  return changed.get(sku) ?? productsBySku.get(sku).price
}
