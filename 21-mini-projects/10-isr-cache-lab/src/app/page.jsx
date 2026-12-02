import { connection } from 'next/server'
import Experiment from './experiment.jsx'

export default async function Home() {
  await connection()

  return (
    <main className="shell">
      <header className="intro">
        <span className="eyebrow">NEXT.JS · SELF-HOSTED</span>
        <h1>ISR 캐시 실험실</h1>
        <p>두 인스턴스의 상품 HTML을 조회하고, 한쪽에서만 가격을 변경한 뒤 다시 비교하세요.</p>
      </header>
      <Experiment mode={process.env.CACHE_MODE} instance={process.env.INSTANCE_ID} />
    </main>
  )
}
