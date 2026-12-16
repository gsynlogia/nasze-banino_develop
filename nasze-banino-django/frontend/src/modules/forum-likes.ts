/** Polubienia odpowiedzi na forum. */

import type { ReplyLikePayload } from "../types/api";
import { hasExactKeys, isFiniteInteger, isRecord, postJson } from "./http";

/** Klucze kontraktu `ReplyLikePayload` — muszą zgadzać się z `api_contracts.py`. */
export const REPLY_LIKE_KEYS = ["replyId", "liked", "likeCount"] as const;

/** Strażnik typu odpowiedzi serwera. */
export function isReplyLikePayload(value: unknown): value is ReplyLikePayload {
  if (!isRecord(value) || !hasExactKeys(value, REPLY_LIKE_KEYS)) {
    return false;
  }
  const { replyId, liked, likeCount } = value;
  return (
    isFiniteInteger(replyId) && typeof liked === "boolean" && isFiniteInteger(likeCount)
  );
}

/** Nakłada stan polubienia na przycisk. */
export function applyLikeState(button: HTMLElement, payload: ReplyLikePayload): void {
  const counter = button.querySelector<HTMLElement>("[data-like-count]");
  if (counter !== null) {
    counter.textContent = String(payload.likeCount);
  }
  button.dataset.liked = payload.liked ? "true" : "false";
  // Kolor spoczynkowy to `text-gray-400` — tak jak stopka odpowiedzi w szablonie.
  button.classList.toggle("text-[#D0021B]", payload.liked);
  button.classList.toggle("text-gray-400", !payload.liked);
}

/** Podłącza obsługę polubień do wszystkich przycisków na stronie. */
export function initReplyLikes(root: ParentNode): void {
  const buttons = root.querySelectorAll<HTMLElement>("[data-like-url]");
  buttons.forEach((button) => {
    button.addEventListener("click", () => {
      const url = button.dataset.likeUrl;
      if (url === undefined || url === "") {
        return;
      }
      void postJson(url)
        .then((data: unknown) => {
          if (isReplyLikePayload(data)) {
            applyLikeState(button, data);
          }
        })
        .catch(() => {
          // Nieudane polubienie zostawia stan bez zmian.
        });
    });
  });
}
