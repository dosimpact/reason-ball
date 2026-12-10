import Link from "next/link";

export default function GenerativeHome() {
  return <main className="mx-auto max-w-4xl p-8">
    <Link href="/" className="text-sm underline">홈</Link>
    <h1 className="mt-8 text-3xl font-semibold">Generative UI</h1>
    <div className="mt-8 flex flex-wrap gap-x-6 gap-y-2">
      <Link href="/open-ui/catalog" className="underline">전체 컴포넌트 카탈로그 보기</Link>
      <Link href="/open-ui/gallery" className="underline">조합·도구 갤러리 보기</Link>
    </div>
  </main>;
}
