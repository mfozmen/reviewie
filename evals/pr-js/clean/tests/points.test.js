import { expect, test } from "vitest";
import { points } from "../src/points.js";

test("gives no point just below 100 cents", () => {
  expect(points(99)).toBe(0);
});

test("gives one point at 100 cents", () => {
  expect(points(100)).toBe(1);
});

test("gives a point for every full 100 cents", () => {
  expect(points(350)).toBe(3);
});
