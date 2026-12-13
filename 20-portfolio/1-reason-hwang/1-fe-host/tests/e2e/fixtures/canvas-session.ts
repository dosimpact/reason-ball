import { test as base, expect } from "@playwright/test";

export { expect };
export type { Locator, Page } from "@playwright/test";

export const test = base.extend({
  context: async ({ context }, use) => {
    const result = await context.request.post("/api/auth/guest", { maxRedirects: 0 });
    expect(result.headers().location).toBe("/research-canvas");
    await use(context);
  },
});
