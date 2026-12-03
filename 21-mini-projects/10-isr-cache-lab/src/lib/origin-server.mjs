import { createServer } from 'node:http'
import { setTimeout as delay } from 'node:timers/promises'
import { catalog, parts, productsBySku } from './catalog.mjs'

const prices = new Map()
const reads = Object.fromEntries(parts.map((part) => [part, 0]))

function json(response, status, body) {
  response.writeHead(status, { 'Content-Type': 'application/json' })
  response.end(JSON.stringify(body))
}

async function readBody(request) {
  let body = ''
  for await (const chunk of request) {
    body += chunk
    if (body.length > 1024) throw new Error('Invalid request body size')
  }
  return JSON.parse(body)
}

const server = createServer(async (request, response) => {
  try {
    if (request.method === 'GET' && request.url === '/stats') return json(response, 200, reads)

    const [, resource, sku, part] = request.url.split('/')
    const product = productsBySku.get(sku)
    if (resource !== 'products' || !product) return json(response, 404, {})

    const price = prices.get(sku) ?? product.price
    if (part === 'price' && request.method === 'GET') return json(response, 200, { price })
    if (part === 'price' && request.method === 'PUT') {
      const body = await readBody(request)
      if (!Number.isSafeInteger(body?.price) || body.price < 1 || body.price > 1000000) {
        return json(response, 400, { error: 'Invalid price' })
      }
      prices.set(sku, body.price)
      return json(response, 200, { price: body.price })
    }

    const partIndex = parts.indexOf(part)
    if (request.method !== 'GET' || partIndex === -1) return json(response, 404, {})

    reads[part]++
    await delay(product.delayMs[partIndex])
    const detail = {
      summary: { name: product.name, description: product.description, price },
      stock: { quantity: product.stock },
      reviews: { rating: product.rating, count: product.reviewCount },
      shipping: { days: product.shippingDays },
      recommendations: { names: catalog.filter((item) => item.sku !== sku).slice(0, 2).map((item) => item.name) },
    }
    return json(response, 200, detail[part])
  } catch (error) {
    console.error(error.message)
    if (!response.destroyed) json(response, 400, { error: 'Invalid request' })
  }
})

server.listen(4100, '0.0.0.0')

process.on('SIGTERM', () => server.close())
