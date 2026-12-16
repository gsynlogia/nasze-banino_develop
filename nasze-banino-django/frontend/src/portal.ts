/**
 * Warstwa przeglądarki portalu Nasze Banino.
 *
 * Zasady, których ten plik pilnuje:
 *  · żadnego luźnego skryptu w szablonie — wszystko przechodzi tędy,
 *  · żadnego typu `any` — dane z serwera są zawężane strażnikami typów,
 *  · kształt odpowiedzi bierzemy z `types/api.ts`, generowanego z Pythona.
 */

import Alpine from "alpinejs";
import "htmx.org";

import { initWeatherWidget } from "./modules/weather";
import { initReplyLikes } from "./modules/forum-likes";
import { initLightbox } from "./modules/lightbox";
import { initObrazZastepczy } from "./modules/obrazy";
import { listingWizardFromPage } from "./modules/listing-wizard";
import { createPriceRange } from "./modules/price-range";
import { createReplyDraft } from "./modules/reply-draft";
import { createAccessibilityPanel } from "./modules/dostepnosc";
import { createMenuMobilne } from "./modules/menu-mobilne";
import { initPasekPilnych } from "./modules/pasek-pilnych";

declare global {
  interface Window {
    Alpine: typeof Alpine;
  }
}

window.Alpine = Alpine;
// Suwak ceny jest udostępniany szablonowi jako komponent Alpine, żeby logika
// została w TypeScripcie, a w szablonie zostało samo wywołanie.
Alpine.data("suwakCeny", createPriceRange);
Alpine.data("brudnopisOdpowiedzi", createReplyDraft);
Alpine.data("kreatorOgloszenia", listingWizardFromPage);
Alpine.data("panelDostepnosci", createAccessibilityPanel);
Alpine.data("menuMobilne", createMenuMobilne);
Alpine.start();

document.addEventListener("DOMContentLoaded", () => {
  initWeatherWidget(document);
  initReplyLikes(document);
  initLightbox(document);
  initObrazZastepczy(document);
  initPasekPilnych(document);
});

// Fragmenty dokładane przez HTMX (podpowiedzi wyszukiwania) też mają miniatury,
// a nie przeszły przez `DOMContentLoaded`. Podłączamy zastępniki na świeżym kawałku.
document.body.addEventListener("htmx:afterSwap", (event: Event) => {
  if (event.target instanceof Element) {
    initObrazZastepczy(event.target);
  }
});
