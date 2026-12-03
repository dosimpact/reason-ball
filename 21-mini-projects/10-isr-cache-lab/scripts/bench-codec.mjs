import assert from 'node:assert/strict'
import { randomBytes } from 'node:crypto'
import { performance } from 'node:perf_hooks'
import { decodeCacheValue, encodeCacheValue } from '../src/lib/cache-value.cjs'

const payload = { rscData: randomBytes(256 * 1024) }
const samples = [
  {
    label: '숫자 배열',
    raw: JSON.stringify(payload),
    decode: (_key, value) => value?.type === 'Buffer' ? Buffer.from(value.data) : value,
  },
  {
    label: 'Base64',
    raw: JSON.stringify(encodeCacheValue(payload)),
    decode: decodeCacheValue,
  },
]

console.table(samples.map(({ label, raw, decode }) => {
  assert.deepEqual(JSON.parse(raw, decode), payload)
  let calls = 0
  const times = Array.from({ length: 9 }, () => {
    const start = performance.now()
    JSON.parse(raw, (key, value) => {
      calls++
      return decode(key, value)
    })
    return performance.now() - start
  }).sort((a, b) => a - b)

  return {
    형식: label,
    '저장 크기 (B)': Buffer.byteLength(raw),
    'reviver 호출/회': calls / times.length,
    '파싱 중앙값 (ms)': times[4].toFixed(2),
  }
}))
