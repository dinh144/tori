export function splitJournalBody(body: string) {
  const newline = /\r\n|\r(?!\n)|\n/.source;
  const blankLine = `[^\\S\\r\\n]*(?:${newline})`;
  return body.split(new RegExp(`(^(?:${blankLine})+|(?:${newline})(?:(?:${blankLine})+|[^\\S\\r\\n]*$))`));
}

function paragraphSlots(parts: string[]) {
  return parts.flatMap((text, index) => index % 2 === 0 && text.trim() ? [index] : []);
}

export function journalParagraphs(body: string) {
  const parts = splitJournalBody(body);
  return paragraphSlots(parts).map((index) => parts[index]);
}

export function moveJournalParagraph(body: string, from: number, to: number) {
  const parts = splitJournalBody(body);
  const slots = paragraphSlots(parts);
  if (slots[from] === undefined || slots[to] === undefined) return body;
  const paragraphs = slots.map((index) => parts[index]);
  const [moved] = paragraphs.splice(from, 1);
  paragraphs.splice(to, 0, moved);
  slots.forEach((slot, index) => { parts[slot] = paragraphs[index]; });
  return parts.join("");
}
