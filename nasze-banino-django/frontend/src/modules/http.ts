/** Wspólna obsługa zapytań do backendu. Jedno miejsce zamiast powtórzeń. */

/** Odczytuje token CSRF z ciasteczka ustawionego przez Django. */
export function csrfToken(source: Document = document): string {
  const match = source.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/);
  return match?.[1] !== undefined ? decodeURIComponent(match[1]) : "";
}

/** Wysyła POST z tokenem CSRF i zwraca surowe dane JSON jako `unknown`. */
export async function postJson(url: string): Promise<unknown> {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "X-CSRFToken": csrfToken(),
      "X-Requested-With": "fetch",
    },
    credentials: "same-origin",
  });
  if (!response.ok) {
    throw new Error(`Serwer odpowiedział kodem ${response.status}`);
  }
  return (await response.json()) as unknown;
}

/** Wysyła POST z danymi formularza i zwraca surowe dane JSON jako `unknown`.
 *
 * `FormData` niesie własny nagłówek typu treści, więc go nie ustawiamy — dopisanie
 * `Content-Type` ręcznie gubi granicę części i serwer nie odczytuje żadnego pola.
 */
export async function postForm(url: string, body: FormData): Promise<unknown> {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "X-CSRFToken": csrfToken(),
      "X-Requested-With": "fetch",
    },
    body,
    credentials: "same-origin",
  });
  if (!response.ok) {
    throw new Error(`Serwer odpowiedział kodem ${response.status}`);
  }
  return (await response.json()) as unknown;
}

/** Zwraca dane JSON z podanego adresu jako `unknown` do dalszego zawężenia. */
export async function getJson(url: string): Promise<unknown> {
  const response = await fetch(url, {
    headers: { "X-Requested-With": "fetch" },
    credentials: "same-origin",
  });
  if (!response.ok) {
    throw new Error(`Serwer odpowiedział kodem ${response.status}`);
  }
  return (await response.json()) as unknown;
}

/** Czy wartość jest obiektem o dających się odczytać właściwościach. */
export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Czy obiekt ma dokładnie oczekiwane klucze — ani mniej, ani więcej.
 *
 * Nadmiarowe pole oznacza, że backend przysłał coś, czego front nie zna. To jest
 * rozjazd kontraktu, więc odrzucamy całą odpowiedź, zamiast po cichu ją przyjąć.
 */
export function hasExactKeys(
  value: Record<string, unknown>,
  keys: readonly string[],
): boolean {
  const actual = Object.keys(value);
  return actual.length === keys.length && keys.every((key) => key in value);
}

/** Czy wartość jest liczbą całkowitą i skończoną. Odrzuca NaN oraz Infinity. */
export function isFiniteInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value);
}
