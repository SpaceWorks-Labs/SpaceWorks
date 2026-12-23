/** The first `prefix_n` nobody uses, so a row added after a removal never takes over another row's key. */
export function firstFreeKey(prefix: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  let number = 1;
  while (used.has(`${prefix}_${number}`)) number += 1;
  return `${prefix}_${number}`;
}
