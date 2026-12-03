import { PHASE_PRODUCTION_BUILD, PHASE_PRODUCTION_SERVER } from "next/constants.js";

/**
 * A production build must never replace the manifests of a running dev server.
 * @param {string} phase
 * @param {string | undefined} override
 */
export function nextOutputDirectory(phase, override) {
  if (override) return override;
  return phase === PHASE_PRODUCTION_BUILD || phase === PHASE_PRODUCTION_SERVER
    ? ".next-production"
    : ".next";
}
