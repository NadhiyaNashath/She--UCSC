// How route advice is laid out. The words are never changed, only split into
// points and marked for emphasis.

// One point per line as the route agent writes it; text without line breaks
// (built from the route data) is split into its sentences. A full stop inside a
// figure such as 1.1 is not followed by a space, so it does not split.
export function advicePoints(advice: string): string[] {
  const lines = advice.includes('\n') ? advice : advice.replace(/([.!?])\s+/g, '$1\n');
  return lines.split('\n')
    // Bullet or bold marks a model may add would show as stray symbols.
    .map((line) => line.replace(/\*\*/g, '').replace(/^\s*[-•*]\s+/, '').trim())
    .filter(Boolean);
}

export interface TextPart {
  text: string;
  strong: boolean;
}

const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

// A point split so that route names and figures with their units stand out.
export function emphasised(point: string, routeNames: string[]): TextPart[] {
  // Longest first, so "Route 12" is not read as "Route 1".
  const names = [...routeNames].sort((a, b) => b.length - a.length).map(escape);
  const figure = '\\d+(?:\\.\\d+)?(?:\\s?(?:km|min(?:ute)?s?)(?![A-Za-z]))?';
  const pattern = new RegExp(`(${[...names, figure].join('|')})`, 'g');
  // With one capturing group, the matches are the odd items.
  return point.split(pattern)
    .map((text, index) => ({ text, strong: index % 2 === 1 }))
    .filter((part) => part.text !== '');
}
