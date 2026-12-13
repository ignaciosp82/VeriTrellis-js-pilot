export function applyDiscount(price, discount) {
  if (discount < 0) throw new RangeError('Discount must be nonnegative');
  return price - discount;
}
