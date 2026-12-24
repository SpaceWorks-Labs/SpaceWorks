/** A name written only in letters a key can't hold (Hindi, Arabic, Japanese…) still needs a key: the next free `prefix_N`. */
export function freeKey(prefix: string, taken: readonly string[], separator = "_") {
  let number = taken.length + 1;
  while (taken.includes(`${prefix}${separator}${number}`)) number += 1;
  return `${prefix}${separator}${number}`;
}
