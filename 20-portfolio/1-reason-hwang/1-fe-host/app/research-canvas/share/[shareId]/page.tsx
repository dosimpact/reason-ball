import type { Metadata } from "next";
import { ResearchCanvasSharedPage } from "@/_pages/research-canvas";

export const metadata: Metadata = {
  title: "공유 대시보드 | 리서치 캔버스",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

export default async function Page({ params }: { params: Promise<{ shareId: string }> }) {
  const { shareId } = await params;
  return <ResearchCanvasSharedPage key={shareId} shareId={shareId} />;
}
