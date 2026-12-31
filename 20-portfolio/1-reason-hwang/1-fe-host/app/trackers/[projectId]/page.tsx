import { notFound } from "next/navigation";
import { trackersEnabled } from "@/_app/api/trackers-access";
import { canvasUser } from "@/_app/api/canvas-access";
import { TrackerWorkspace } from "@/_pages/trackers";

export const dynamic = "force-dynamic";

export default async function TrackerProjectPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  if (!trackersEnabled()) notFound();
  const { projectId } = await params;
  if (!/^[a-z0-9][a-z0-9_-]{0,31}$/.test(projectId)) notFound();
  const userId = await canvasUser();
  return <TrackerWorkspace initialProjectId={projectId} isAuthenticated={Boolean(userId)} />;
}
