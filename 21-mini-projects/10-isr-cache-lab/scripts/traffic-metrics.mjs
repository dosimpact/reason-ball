function percentile(sorted, fraction) {
  return Number(sorted[Math.ceil(sorted.length * fraction) - 1].toFixed(3))
}

function timings(rows, field) {
  const sorted = rows.map((row) => row[field]).sort((left, right) => left - right)
  return { p50: percentile(sorted, 0.50), p95: percentile(sorted, 0.95) }
}

export function summarize(rows, originReads, elapsedMs) {
  const cacheStatuses = new Map()
  for (const row of rows) {
    const status = row.cache ?? 'NONE'
    cacheStatuses.set(status, (cacheStatuses.get(status) ?? 0) + 1)
  }

  return {
    requests: rows.length,
    wallMs: Number(elapsedMs.toFixed(3)),
    ttfbMs: timings(rows, 'firstByteMs'),
    completeMs: timings(rows, 'completeMs'),
    originReads: Object.values(originReads).reduce((sum, count) => sum + count, 0),
    originReadsByPart: originReads,
    renderIds: new Set(rows.map((row) => row.renderId)).size,
    shellFirst: rows.filter((row) => row.shellFirst).length,
    stale: rows.filter((row) => row.price !== row.expectedPrice).length,
    cacheStatuses: Object.fromEntries(cacheStatuses),
  }
}
