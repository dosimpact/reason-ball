import { Suspense } from 'react'
import { notFound } from 'next/navigation'
import { productsBySku } from '../../../lib/catalog.mjs'
import ProductDetails from '../../product-details.jsx'

export const dynamic = 'force-dynamic'

export default async function StreamingProductPage({ params }) {
  const { sku } = await params
  if (!productsBySku.has(sku)) notFound()

  return (
    <Suspense fallback={<p className="shell" data-loading-product>상품 정보를 불러오는 중…</p>}>
      <ProductDetails sku={sku} />
    </Suspense>
  )
}
