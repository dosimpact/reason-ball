import type { Metadata } from "next";
import { canvasUser } from "@/_app/api/canvas-access";
import { ResearchCanvasPage } from "@/_pages/research-canvas";
import { Button } from "@/shared/ui/button";

export const metadata: Metadata = { title: "리서치 캔버스" };

export default async function CanvasEntry({ searchParams }: {
  searchParams: Promise<{ share?: string; authError?: string; thread?: string; id?: string }>;
}) {
  const { share, authError, thread, id } = await searchParams;
  const user = await canvasUser();
  if (user || share) return <ResearchCanvasPage key={user ?? "guest"} guest={!user} openingSavedCanvas={Boolean(thread || id)} />;
  return <main className="grid min-h-svh place-items-center p-6">
    <section className="w-full max-w-sm space-y-5">
      <h1 className="text-2xl font-semibold">리서치 캔버스</h1>
      <p className="text-muted-foreground text-sm leading-6">이 브라우저에서 나만의 조사와 대화를 이어갈 수 있습니다. 로그아웃하거나 쿠키를 지우면 게스트 작업을 다시 열 수 없습니다.</p>
      {authError && <p role="alert">게스트 로그인에 실패했습니다. 잠시 후 다시 시도해 주세요.</p>}
      <form action="/api/auth/guest" method="post"><Button className="w-full" type="submit">게스트로 시작</Button></form>
    </section>
  </main>;
}
