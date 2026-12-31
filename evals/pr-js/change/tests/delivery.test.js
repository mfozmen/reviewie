import { expect, test } from "vitest";
import { deliveryPrice } from "../src/delivery.js";

const order = (price) => [{ price, quantity: 1 }];

test("charges 499 for a small order", () => {
  expect(deliveryPrice(order(1000), 2)).toBe(499);
});

test("is free for a large order", () => {
  expect(deliveryPrice(order(9000), 2)).toBe(0);
});

test("adds the heavy fee", () => {
  expect(deliveryPrice(order(1000), 30)).toBe(799);
});
