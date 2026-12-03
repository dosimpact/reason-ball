import { notFound } from 'next/navigation'
import { productsBySku } from '../../../lib/catalog.mjs'
import ProductDetails from '../../product-details.jsx'

export const revalidate = 300

// Generate on the first visit so both instances start without cached HTML.
export function generateStaticParams() {
  return []
}

export default async function ProductPage({ params }) {
  const { sku } = await params
  if (!productsBySku.has(sku)) notFound()
  return <ProductDetails sku={sku} />
}
