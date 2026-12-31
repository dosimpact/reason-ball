import { notFound, redirect } from "next/navigation";
import { trackersEnabled } from "@/_app/api/trackers-access";

export const dynamic = "force-dynamic";

export default function TrackersIndexPage() {
  if (!trackersEnabled()) notFound();
  redirect("/trackers/gold");
}
