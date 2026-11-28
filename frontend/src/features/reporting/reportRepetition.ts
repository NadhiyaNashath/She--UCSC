/** Advisory defaults matching Integrity's repetition rules. No text is sent or saved. */
export function hasReportRepetition(text: string): boolean {
  const content = text.normalize('NFC').toLowerCase().replace(/\s+/gu, ' ').trim()
    .replace(/\[[a-z][a-z0-9_]*\]/giu, '');
  if (/([\p{L}\p{N}])\1{11,}/u.test(content)) return true;
  const groupCharacters = [...content.matchAll(/([\p{L}\p{N}])\1{3,}/gu)]
    .reduce((count, match) => count + [...match[0]].length, 0);
  const alphanumericCount = [...content].filter((character) => /[\p{L}\p{N}]/u.test(character)).length;
  if (groupCharacters >= 24 && groupCharacters >= 0.8 * alphanumericCount) return true;

  const words = content.split(/\s+/u)
    .map((word) => word.replace(/^[.,!?;:()"…—-]+|[.,!?;:()"…—-]+$/gu, ''))
    .filter((word) => /[\p{L}\p{N}]/u.test(word));
  const counts = new Map<string, number>();
  for (const word of words) counts.set(word, (counts.get(word) ?? 0) + 1);
  const common = [...counts.values()].sort((left, right) => right - left);
  if (words.length >= 20 && (common[0] ?? 0) >= 0.8 * words.length) return true;
  if (words.length >= 8 && common.length >= 2 && common[1] >= 3
    && common[0] + common[1] >= 0.8 * words.length) return true;

  for (let width = 4; width <= Math.min(12, Math.floor(words.length / 4)); width += 1) {
    for (let offset = 0; offset < width; offset += 1) {
      let previous: string | undefined;
      let repetitions = 0;
      for (let index = offset; index + width <= words.length; index += width) {
        const block = words.slice(index, index + width);
        if (new Set(block).size < 2) {
          previous = undefined;
          repetitions = 0;
          continue;
        }
        const key = JSON.stringify(block);
        repetitions = key === previous ? repetitions + 1 : 1;
        previous = key;
        if (repetitions >= 4 && repetitions * width >= 0.8 * words.length) return true;
      }
    }
  }
  return false;
}
