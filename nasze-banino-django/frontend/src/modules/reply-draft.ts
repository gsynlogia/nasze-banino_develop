/**
 * Brudnopis odpowiedzi w wątku forum.
 *
 * W szablonie React przycisk „Cytuj” nic nie robił. Tutaj wkleja cytowany wpis
 * do pola odpowiedzi — wygląd ten sam, a przycisk ma sens.
 */

/** Stan pola odpowiedzi. Kształt czytany przez Alpine w szablonie. */
interface ReplyDraftState {
  content: string;
  quote(author: string, text: string): void;
}

/** Buduje cytat w konwencji forum: każdy wiersz poprzedzony znakiem „>”. */
export function buildQuote(author: string, text: string): string {
  const quoted = text
    .split("\n")
    .map((line) => `> ${line}`)
    .join("\n");
  return `@${author}:\n${quoted}\n\n`;
}

/** Tworzy stan brudnopisu dla jednego wątku. */
export function createReplyDraft(): ReplyDraftState {
  return {
    content: "",
    quote(author: string, text: string): void {
      this.content = buildQuote(author, text) + this.content;
    },
  };
}
