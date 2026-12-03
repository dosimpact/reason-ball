function encodeCacheValue(value) {
  if (Buffer.isBuffer(value)) {
    return { type: 'Buffer', base64: value.toString('base64') }
  }
  if (value instanceof Map) {
    return { type: 'Map', entries: Array.from(value, ([key, item]) => [key, encodeCacheValue(item)]) }
  }
  if (Array.isArray(value)) {
    return value.map(encodeCacheValue)
  }
  if (value && typeof value === 'object') {
    return Object.fromEntries(
      Object.entries(value).map(([key, item]) => [key, encodeCacheValue(item)]),
    )
  }
  return value
}

function decodeCacheValue(_key, value) {
  if (value?.type === 'Buffer' && typeof value.base64 === 'string') {
    return Buffer.from(value.base64, 'base64')
  }
  if (value?.type === 'Map' && Array.isArray(value.entries)) {
    return new Map(value.entries)
  }
  return value
}

module.exports = { encodeCacheValue, decodeCacheValue }
