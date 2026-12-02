import { randomUUID } from 'node:crypto'
import { readDetails } from '../lib/product.mjs'

export default async function ProductDetails({ sku }) {
  const [summary, stock, reviews, shipping, recommendations] = await readDetails(sku)
  const instance = process.env.INSTANCE_ID
  const renderId = randomUUID()

  return (
    <main className="shell product" data-price={summary.price} data-rendered-by={instance} data-render-id={renderId}>
      <a href="/">← 실험으로 돌아가기</a>
      <span className="eyebrow">상품 상세</span>
      <h1>{summary.name}</h1>
      <p>{summary.description}</p>
      <p className="price">{summary.price.toLocaleString('ko-KR')}원</p>
      <dl>
        <div><dt>재고</dt><dd>{stock.quantity}개</dd></div>
        <div><dt>리뷰</dt><dd>{reviews.rating}점 · {reviews.count}개</dd></div>
        <div><dt>출고</dt><dd>{shipping.days}일 이내</dd></div>
        <div><dt>추천 상품</dt><dd>{recommendations.names.join(' · ')}</dd></div>
        <div><dt>HTML 생성 인스턴스</dt><dd>{instance}</dd></div>
        <div><dt>렌더 ID</dt><dd><code>{renderId}</code></dd></div>
      </dl>
    </main>
  )
}
