import assert from 'node:assert/strict'
import { randomUUID } from 'node:crypto'
import { setTimeout as delay } from 'node:timers/promises'
import { probeProduct } from '../src/lib/probe.mjs'
import { productPath } from '../src/lib/product.mjs'
import { compose } from './compose.mjs'

const project = `isr-verify-${randomUUID().slice(0, 8)}`
const env = { ...process.env, LAB_PORT_A: '0', LAB_PORT_B: '0', CACHE_MODE: 'local' }
const run = (args, capture) => compose(['-p', project, ...args], env, capture)

async function changePrice(baseUrl, price) {
  const response = await fetch(new URL('/api/lab', baseUrl), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ price }),
    signal: AbortSignal.timeout(8000),
  })
  assert.equal(response.status, 200)
  assert.deepEqual(await response.json(), { price, invalidatedBy: 'A' })
}

async function verify(mode) {
  env.CACHE_MODE = mode
  run(['up', '--no-build', '--wait', '--wait-timeout', '90'])
  const a = `http://${run(['port', 'app-a', '3000'], true)}`
  const b = `http://${run(['port', 'app-b', '3000'], true)}`

  const beforeA = await probeProduct(a, 'A')
  // Cross the one-second Next.js fallback TTL before B reads A's cache.
  if (mode === 'shared') await delay(1200)
  const beforeB = await probeProduct(b, 'B')
  assert.equal(beforeA.price, beforeB.price)
  assert.equal(beforeA.renderedBy, 'A')

  if (mode === 'local') {
    assert.equal(beforeB.renderedBy, 'B')
    assert.notEqual(beforeA.renderId, beforeB.renderId)
  } else {
    assert.equal(beforeB.renderedBy, 'A')
    assert.equal(beforeA.renderId, beforeB.renderId)
    assert.equal(beforeB.cache, 'HIT')
  }

  const nextPrice = beforeA.price + 1000
  await changePrice(a, nextPrice)
  // Hit B first to prove it learns about A's invalidation without another request to A.
  const afterB = await probeProduct(b, 'B')
  const afterA = await probeProduct(a, 'A')
  assert.equal(afterA.price, nextPrice)
  assert.notEqual(afterA.renderId, beforeA.renderId)

  if (mode === 'local') {
    assert.equal(afterB.price, beforeB.price)
    assert.equal(afterB.renderId, beforeB.renderId)
    assert.equal(afterB.cache, 'HIT')
  } else {
    assert.equal(afterB.price, nextPrice)
    assert.equal(afterB.renderedBy, 'B')
    assert.equal(afterA.renderId, afterB.renderId)

    const rsc = await fetch(new URL(productPath(), a), {
      headers: { RSC: '1' },
      signal: AbortSignal.timeout(8000),
    })
    assert.match(rsc.headers.get('content-type') ?? '', /^text\/x-component/)
    assert.match(await rsc.text(), new RegExp(afterA.renderId))
  }
  console.log(`${mode}: A ${beforeA.price} → ${afterA.price}, B ${beforeB.price} → ${afterB.price}`)
}

try {
  run(['build', 'app-a'])
  await verify('local')
  await verify('shared')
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
