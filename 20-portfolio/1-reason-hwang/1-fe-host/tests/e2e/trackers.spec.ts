import { expect, test } from "@playwright/test";

test.describe("Trackers API and page guards", () => {
  test("unauthenticated API requests return 401 or 404 when disabled", async ({ request }) => {
    const res = await request.get("/api/trackers/v1/projects");
    expect([401, 404]).toContain(res.status());
    expect(res.headers()["cache-control"]).toContain("no-store");
  });

  test("generic graph proxies block tracker routes", async ({ request }) => {
    for (const prefix of ["/api/fastapi-langgraph", "/api/langgraph", "/api/langgraph-runtime"]) {
      const res = await request.get(`${prefix}/trackers/v1/projects`);
      expect(res.status()).toBe(404);
    }
  });
});
