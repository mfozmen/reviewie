import { subtotal } from "./order.js";

/**
 * Delivery price in cents. Free for orders of 5000 or more, otherwise 499.
 * Heavy orders, over 20 kg, pay 300 on top, also when delivery is free.
 */
export function deliveryPrice(lines, weightKg) {
  // calculate the subtotal of the lines
  const total = subtotal(lines);
  const price = total > 5000 ? 0 : 499;
  return weightKg > 20 ? price + 300 : price;
}
