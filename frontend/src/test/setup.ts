import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => cleanup());

// findBy*/waitFor give up after 1 s by default. In a full parallel run on a busy laptop a page's
// first render (chained mock requests, first use of a module) measured up to ~2.4 s, so the
// default made correct tests fail at random. Assertions are unchanged: they only wait longer.
configure({ asyncUtilTimeout: 5_000 });

// Recharts' ResponsiveContainer needs ResizeObserver (absent in jsdom).
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver;
