import type { Page } from "@playwright/test";

type Reply = { event: "values" | "error"; data: Record<string, unknown> };

export async function mockUnifiedChat(page: Page, options: { missing?: boolean; reply?: Reply; development?: boolean; beforeDiscovery?: Promise<void> } = {}) {
  const graphId = options.development ? "starter_graph" : "unified_chat_agent";
  const apiPath = options.development ? "langgraph-runtime" : "fastapi-langgraph";
  const calls: { path: string; body: Record<string, unknown> }[] = [];
  const reply = options.reply ?? {
    event: "values",
    data: {
      messages: [{ type: "ai", id: "answer", content: "분석 완료" }],
      presentation: {
        id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
        program: 'chart = Text("OpenUI 파동 분석 테스트")\nroot = Col([chart])',
        canvasItems: [{ id: "chart", title: "분석 차트", declaration: "chart" }],
      },
    },
  };
  await page.route(`**/api/${apiPath}/**`, async route => {
    const path = new URL(route.request().url()).pathname;
    const body = route.request().method() === "POST" ? route.request().postDataJSON() ?? {} : {};
    calls.push({ path, body });
    if (path.endsWith("/assistants/search")) {
      await options.beforeDiscovery;
      return route.fulfill({
        json: (options.missing ? ["starter_graph"] : [graphId]).map(id => ({ assistant_id: id, graph_id: id })),
      });
    }
    if (path.endsWith("/schemas")) return route.fulfill({ json: { input_schema: { type: "object" } } });
    if (path.endsWith("/threads/search")) return route.fulfill({ json: [] });
    if (path.endsWith("/threads")) return route.fulfill({ json: { thread_id: "fixture-thread", metadata: body.metadata } });
    if (path.endsWith("/runs/fixture-run")) return route.fulfill({ json: { run_id: "fixture-run", status: "success" } });
    if (path.endsWith("/runs/stream")) return route.fulfill({
      contentType: "text/event-stream",
      body: `event: metadata\ndata: {"run_id":"fixture-run"}\n\nevent: ${reply.event}\ndata: ${JSON.stringify(reply.data)}\n\n`,
    });
    return route.fulfill({ status: 404, json: { detail: path } });
  });
  return calls;
}
