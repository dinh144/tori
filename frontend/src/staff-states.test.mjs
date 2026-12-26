import { readFileSync } from "node:fs";
import { expect, test } from "vitest";

import { statusLabel } from "./staff-status";

const server = (file) => readFileSync(new URL(`../../backend/tori/${file}`, import.meta.url), "utf8");

test("every state of an order, a parcel, a visit or a return has its own words for staff in both languages", () => {
  const models = [...server("models.py").matchAll(/"(?:state|status) IN \(([^)]*)\)"/g)].flatMap(([, list]) => [...list.matchAll(/'(\w+)'/g)].map(([, state]) => state));
  const visits = [...server("workshop.py").match(/capacity_states = \(([^)]*)\)/s)[1].matchAll(/"(\w+)"/g)].map(([, state]) => state);
  const shown = ["pending", "checking", "kept", "closed", "reserved", "preparing", "shipped", "delivered", "cancelled", "returning", "returned", "allocated", "in_transit", "arrived", "cancelled_by_customer", "cancelled_by_shop", ...visits];
  expect(models).toEqual(expect.arrayContaining(["pending", "in_transit", "returning"]));
  expect(shown.filter((state) => statusLabel(state, "vi") === state.replaceAll("_", " "))).toEqual([]);
  expect(shown.filter((state) => statusLabel(state, "en").includes("_"))).toEqual([]);
});

const words = readFileSync(new URL("./admin.tsx", import.meta.url), "utf8");
test("the assistant's log has words for every tool", () => {
  const tools = [...server("assistant_tools.py").match(/^TOOLS:[^]*?^}/m)[0].matchAll(/^    "(\w+)": \(/gm)].map(([, name]) => name);
  expect(tools.length).toBeGreaterThan(4);
  expect(tools.filter((name) => !words.includes(`${name}: ["`))).toEqual([]);
});
