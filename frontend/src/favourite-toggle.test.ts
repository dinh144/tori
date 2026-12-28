import { expect, test } from "vitest";
import { favouriteStore } from "./favourite-toggle";

function slowShop() {
  const sent: boolean[] = [];
  const answers: ((fail?: boolean) => void)[] = [];
  const store = favouriteStore((_, on) => new Promise((done, failed) => {
    sent.push(on);
    answers.push((fail) => fail ? failed(new Error()) : done());
  }));
  const answer = async (fail?: boolean) => { answers.shift()!(fail); await new Promise((next) => setTimeout(next)); };
  return { store, sent, answer };
}

test("two quick presses end as the heart shows", async () => {
  const { store, sent, answer } = slowShop();
  void store.press("a");
  void store.press("a");
  expect(store.isOn("a")).toBe(false);
  await answer();
  await answer();
  expect(sent).toEqual([true, false]);
  expect(store.isOn("a")).toBe(false);
});

test("a failed press shows what the shop still holds", async () => {
  const { store, answer } = slowShop();
  const pressed = store.press("a").catch(() => "failed");
  await answer(true);
  expect(await pressed).toBe("failed");
  expect(store.isOn("a")).toBe(false);
});

test("a list asked for before a press does not undo it", async () => {
  const { store, answer } = slowShop();
  const late = store.loading();
  void store.press("a");
  await answer();
  late([]);
  expect(store.isOn("a")).toBe(true);
});
