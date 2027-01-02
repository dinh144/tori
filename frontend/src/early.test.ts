import { afterEach, expect, it, vi } from "vitest";
import { ask } from "./early";

afterEach(() => vi.unstubAllGlobals());

function page(answer: Promise<Response | void>) {
  const again = new Response("asked again");
  const fetch = vi.fn(async () => again);
  vi.stubGlobal("fetch", fetch);
  vi.stubGlobal("window", { early: { address: "/api/cart", answer } });
  return { fetch, again };
}

it("gives the early answer to the first request for its address only", async () => {
  const early = new Response("early");
  const { fetch, again } = page(Promise.resolve(early));
  expect(await ask("/api/me", {})).toBe(again);
  expect(await ask("/api/cart", { method: "POST" })).toBe(again);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(await ask("/api/cart", { method: "GET" })).toBe(early);
  expect(fetch).toHaveBeenCalledTimes(2);
  expect(await ask("/api/cart", {})).toBe(again);
});

it("asks again when the early request got no answer", async () => {
  const { again } = page(Promise.resolve());
  expect(await ask("/api/cart", {})).toBe(again);
});

it("refuses the early answer to a page that has left, as fetch does", async () => {
  page(Promise.resolve(new Response("early")));
  await expect(ask("/api/cart", { signal: AbortSignal.abort() })).rejects.toThrow("aborted");
});

it("aborts even while the early request is still waiting", async () => {
  let release!: (response: Response) => void;
  page(new Promise((resolve) => { release = resolve; }));
  const controller = new AbortController();
  const answer = ask("/api/cart", { signal: controller.signal });
  controller.abort();
  const outcome = await Promise.race([
    answer.catch((error: unknown) => error),
    new Promise((resolve) => setTimeout(() => resolve("still waiting"), 0)),
  ]);
  release(new Response("late"));
  expect(outcome).toMatchObject({ name: "AbortError" });
});
