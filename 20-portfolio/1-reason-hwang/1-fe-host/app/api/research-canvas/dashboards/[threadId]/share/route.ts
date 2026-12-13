export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export {
  readLiveSettings as GET,
  writeLiveSettings as PUT,
  deleteLiveSettings as DELETE,
} from "@/_app/api/research-canvas-shares/routes";
