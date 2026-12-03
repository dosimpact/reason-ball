import assert from 'node:assert/strict'
import { test } from 'node:test'
import { catalog, productsBySku } from '../src/lib/catalog.mjs'
import { firstSeed, makeTraffic, mutations, trafficMix } from '../fixtures/workload.mjs'

test('the seeded workload preserves product diversity and never routes repeated products to just one instance', () => {
  assert.equal(catalog.length, 60)
  assert.equal(productsBySku.size, catalog.length)
  const traffic = makeTraffic(firstSeed)
  assert.deepEqual(traffic, makeTraffic(firstSeed))
  assert.notDeepEqual(traffic, makeTraffic(firstSeed + 1))

  const countsByTier = {}
  const instancesBySku = new Map()
  for (const { sku, instance } of traffic) {
    const { tier } = productsBySku.get(sku)
    countsByTier[tier] = (countsByTier[tier] ?? 0) + 1
    const sequence = instancesBySku.get(sku) ?? []
    sequence.push(instance)
    instancesBySku.set(sku, sequence)
  }
  assert.deepEqual(countsByTier, trafficMix)
  for (const sequence of instancesBySku.values()) {
    if (sequence.length > 1) assert.ok(sequence.includes('A') && sequence.includes('B'))
  }
  for (const { sku } of mutations) {
    const sequence = instancesBySku.get(sku)
    assert.ok(sequence.includes('A') && sequence.includes('B'))
  }
})
