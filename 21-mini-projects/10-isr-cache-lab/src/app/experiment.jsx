'use client'

import { useState } from 'react'

const won = new Intl.NumberFormat('ko-KR')

async function requestLab(options) {
  const response = await fetch('/api/lab', options)
  const body = await response.json()
  if (!response.ok) throw new Error(body.error ?? `HTTP ${response.status}`)
  return body
}

export default function Experiment({ mode, instance }) {
  const [result, setResult] = useState(null)
  const [price, setPrice] = useState('')
  const [update, setUpdate] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState(null)

  async function run(operation) {
    setBusy(true)
    setError(null)
    try {
      await operation()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setBusy(false)
    }
  }

  function observe() {
    return run(async () => {
      setResult(await requestLab({ cache: 'no-store' }))
      setUpdate(null)
    })
  }

  function changePrice(event) {
    event.preventDefault()
    return run(async () => {
      const saved = await requestLab({
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ price: Number(price) }),
      })
      setUpdate(saved)
      setPrice('')
    })
  }

  return (
    <>
      <section className="controls" aria-labelledby="controls-title">
        <div>
          <h2 id="controls-title">{mode === 'shared' ? 'Redis 공유 캐시' : '인스턴스별 파일 캐시'}</h2>
          <p>이 화면은 인스턴스 {instance}에서 실행 중입니다.</p>
        </div>
        <button disabled={busy} onClick={observe}>A → B 응답 조회</button>
        <form onSubmit={changePrice}>
          <label htmlFor="price">새 상품 가격 (원)</label>
          <div className="form-row">
            <input id="price" type="number" min="1" max="1000000" step="1" required value={price}
              onChange={(event) => setPrice(event.target.value)} />
            <button className="secondary" disabled={busy}>저장 · 경로 무효화</button>
          </div>
        </form>
        {update && <p role="status" className="status">{update.invalidatedBy}에서 {won.format(update.price)}원으로 저장했습니다. 응답을 다시 조회하세요.</p>}
        {error && <p role="alert" className="error">{error}</p>}
      </section>
      <section className="observations" aria-labelledby="observations-title" aria-busy={busy}>
        <div className="section-title">
          <h2 id="observations-title">마지막 조회 결과</h2>
          {result && <span>조회 시 원본 가격 <strong>{won.format(result.sourcePrice)}원</strong></span>}
        </div>
        {result ? (
          <div className="samples">
            {result.samples.map((sample) => (
              <article key={sample.instance}>
                <header>
                  <h3>인스턴스 {sample.instance}</h3>
                  <code className="cache">{sample.cache ?? '헤더 없음'}</code>
                </header>
                <p className="price">{won.format(sample.price)}원</p>
                <dl>
                  <div><dt>HTML 생성 인스턴스</dt><dd>{sample.renderedBy}</dd></div>
                  <div><dt>렌더 ID</dt><dd><code>{sample.renderId}</code></dd></div>
                </dl>
              </article>
            ))}
          </div>
        ) : <p>아직 조회한 응답이 없습니다.</p>}
        <nav className="product-links" aria-label="상품 상세 비교">
          <a href="/products/coffee">ISR 상품 HTML 열기 ↗</a>
          <a href="/ssr/coffee">Streaming SSR 열기 ↗</a>
        </nav>
      </section>
    </>
  )
}
