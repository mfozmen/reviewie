import { expect, test } from "vitest";
import { subtotal } from "../src/order.js";

test("adds up price times quantity", () => {
  expect(subtotal([{ price: 250, quantity: 3 }, { price: 100, quantity: 1 }])).toBe(850);
});
