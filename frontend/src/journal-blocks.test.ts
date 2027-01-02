import { describe, expect, it } from "vitest";
import { journalParagraphs, moveJournalParagraph, splitJournalBody } from "./journal-blocks";

describe("journal paragraphs", () => {
  it.each(["", " \n\t\n ", "\n\n  Đoạn đầu  \n\n", "- One\n- Two\n\t\nLast\n", "First\r\nline\r\n\r\nLast\r", "First\r\rLast"])(
    "round-trips %j without an order change",
    (body) => expect(splitJournalBody(body).join("")).toBe(body),
  );

  it("moves paragraphs, not individual list lines or separator whitespace", () => {
    const body = "\n\nFirst\r\nline\r\n \r\n- One\n- Two\n\nLast\n\n ";
    expect(journalParagraphs(body)).toEqual(["First\r\nline", "- One\n- Two", "Last"]);
    expect(moveJournalParagraph(body, 0, 2)).toBe("\n\n- One\n- Two\r\n \r\nLast\n\nFirst\r\nline\n\n ");
    expect(moveJournalParagraph(body, 2, 0)).toBe("\n\nLast\r\n \r\nFirst\r\nline\n\n- One\n- Two\n\n ");
    expect(moveJournalParagraph(body, 0, -1)).toBe(body);
    const edged = "\nFirst\n\nLast\n";
    expect(moveJournalParagraph(edged, 0, 1)).toBe("\nLast\n\nFirst\n");
  });
});
