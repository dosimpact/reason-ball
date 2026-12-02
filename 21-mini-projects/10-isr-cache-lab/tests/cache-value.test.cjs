const assert = require('node:assert/strict')
const { test } = require('node:test')
const { encodeCacheValue, decodeCacheValue } = require('../src/lib/cache-value.cjs')

test('retains the binary RSC payload and segment map without numeric byte arrays', () => {
  const value = {
    kind: 'APP_PAGE',
    html: '<h1>커피</h1>',
    rscData: Buffer.from([0, 1, 254, 255]),
    segmentData: new Map([['/coffee', Buffer.from('커피')]]),
  }
  const raw = JSON.stringify(encodeCacheValue(value))
  assert.match(raw, /"base64":"AAH\+\/w=="/)
  assert.deepEqual(JSON.parse(raw, decodeCacheValue), value)
})
