import type { NextConfig } from "next";
import path from "node:path";
import { nextOutputDirectory } from "./scripts/next-output-dir.mjs";

const workspaceRoot = path.resolve(__dirname, "..");
// react-lang auto-mounts a CDN-backed Inspect/deployment widget in development.
// Keep diagnostics an explicit app choice; never alter generated answer text.
const openuiDevtoolsEnabled = process.env.OPENUI_DEVTOOLS === "true";
const disabledDevtools = path.resolve(__dirname, "src/shared/config/openui-devtools-disabled.ts");

const nextConfig: NextConfig = {
  // The bottom-left Next badge covers the sidebar toggle in development.
  devIndicators: false,
  outputFileTracingRoot: workspaceRoot,
  turbopack: { root: workspaceRoot, resolveAlias: openuiDevtoolsEnabled ? {} : { "@openuidev/devtools": "./src/shared/config/openui-devtools-disabled.ts" } },
  webpack(config) {
    if (!openuiDevtoolsEnabled) {
      config.resolve ??= {};
      config.resolve.alias = { ...config.resolve.alias, "@openuidev/devtools$": disabledDevtools };
    }
    return config;
  },
  eslint: {
    ignoreDuringBuilds: true,
  },
  reactStrictMode: true,
  async redirects() {
    const retiredChatRoutes = [
      "/technical-analysis",
      "/technical-analysis/canvas",
      "/talib-chat",
      "/sec-api-agent",
      "/sec-chat",
      "/sec-modeling-chat",
    ];
    return [
      { source: "/", destination: "/research-canvas", permanent: false },
      ...retiredChatRoutes.map(source => ({ source, destination: "/deep-agent-chat", permanent: false })),
      { source: "/chat", destination: "/langgraph-dev-chat", permanent: false },
      { source: "/desk", destination: "/research-canvas", permanent: true },
    ];
  },
};

export default function configureNext(phase: string): NextConfig {
  return { ...nextConfig, distDir: nextOutputDirectory(phase, process.env.NEXT_DIST_DIR) };
}
