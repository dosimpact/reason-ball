import { request } from 'node:http'
import { parts } from './catalog.mjs'

export const sku = 'coffee'
export const productPath = (id = sku) => `/products/${id}`

// Use production Node HTTP so the experiment isolates the page cache from Next.js Data Cache.
function requestOrigin(path, method = 'GET', payload) {
  return new Promise((resolve, reject) => {
    const body = payload === undefined ? undefined : JSON.stringify(payload)
    const outgoing = request(new URL(path, process.env.ORIGIN_URL), {
      method,
      signal: AbortSignal.timeout(5000),
      headers: body && { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(body) },
    }, async (response) => {
      try {
        let raw = ''
        for await (const chunk of response.setEncoding('utf8')) raw += chunk
        if (response.statusCode !== 200) throw new Error(`Product origin returned HTTP ${response.statusCode}`)
        resolve(JSON.parse(raw))
      } catch (error) {
        reject(error)
      }
    })
    outgoing.on('error', reject)
    outgoing.end(body)
  })
}

export async function readPrice(id = sku) {
  return (await requestOrigin(`${productPath(id)}/price`)).price
}

export function writePrice(price, id = sku) {
  return requestOrigin(`${productPath(id)}/price`, 'PUT', { price })
}

export async function readDetails(id) {
  return Promise.all(parts.map((part) => requestOrigin(`${productPath(id)}/${part}`)))
}
