import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

describe("site branding", () => {
  it("names the site Cricket Atlas in the page title and description", () => {
    const html = readFileSync(resolve(__dirname, "../index.html"), "utf-8");
    expect(html).toContain("<title>Cricket Atlas</title>");
    expect(html).toMatch(/<meta\s+name="description"\s+content="Cricket Atlas:/);
    expect(html).not.toMatch(/Cricket Intelligence/i);
  });
});
