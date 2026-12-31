/** Loyalty points for an order: one for every full 100 cents. */
export function points(totalCents) {
  return Math.floor(totalCents / 100);
}
