import { revalidatePath } from 'next/cache'
import { productPath, readPrice, sku, writePrice } from '../../../lib/product.mjs'
import { productsBySku } from '../../../lib/catalog.mjs'
import { probeProduct } from '../../../lib/probe.mjs'

export async function GET() {
  try {
    const sourcePrice = await readPrice()
    const a = await probeProduct(process.env.INSTANCE_A_URL, 'A')
    const b = await probeProduct(process.env.INSTANCE_B_URL, 'B')
    return Response.json({ sourcePrice, samples: [a, b] })
  } catch (error) {
    console.error(error)
    return Response.json({ error: '원본 데이터 또는 인스턴스 응답을 확인할 수 없습니다.' }, { status: 502 })
  }
}

export async function POST(request) {
  if (request.headers.get('content-type')?.split(';')[0] !== 'application/json') {
    return Response.json({ error: 'application/json 요청이 필요합니다.' }, { status: 415 })
  }
  const { price, sku: productSku = sku } = (await request.json().catch(() => null)) ?? {}
  if (!productsBySku.has(productSku)) {
    return Response.json({ error: '상품을 찾을 수 없습니다.' }, { status: 404 })
  }
  if (!Number.isSafeInteger(price) || price < 1 || price > 1000000) {
    return Response.json({ error: '가격은 1원부터 1,000,000원까지의 정수여야 합니다.' }, { status: 400 })
  }

  try {
    await writePrice(price, productSku)
    revalidatePath(productPath(productSku))
    return Response.json({ price, invalidatedBy: process.env.INSTANCE_ID })
  } catch (error) {
    console.error(error)
    return Response.json({ error: '가격 저장 중 오류가 발생했습니다.' }, { status: 503 })
  }
}
