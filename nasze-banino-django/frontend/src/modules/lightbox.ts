/** Podgląd pełnoekranowy zdjęć w galerii — odpowiednik lightboxa z szablonu. */

interface LightboxState {
  readonly images: readonly HTMLAnchorElement[];
  readonly thumbs: readonly HTMLElement[];
  index: number;
}

/** Wylicza kolejny indeks z zawinięciem na końcach listy.
 *
 * Podwójne modulo jest konieczne: pojedyncze `(current + delta + total) % total`
 * daje wynik ujemny, gdy `delta` jest większe niż długość listy.
 */
export function nextIndex(current: number, delta: number, total: number): number {
  if (total <= 0) {
    return 0;
  }
  return (((current + delta) % total) + total) % total;
}

/** Klasy miniatury aktywnej i pozostałych — 1:1 z paskiem miniatur w szablonie. */
const THUMB_ACTIVE = ["border-[#D0021B]"] as const;
const THUMB_IDLE = ["border-transparent", "opacity-50", "hover:opacity-80"] as const;

/** Zaznacza miniaturę odpowiadającą pokazywanemu zdjęciu. */
export function markActiveThumb(thumbs: readonly HTMLElement[], index: number): void {
  thumbs.forEach((thumb, position) => {
    const isActive = position === index;
    THUMB_ACTIVE.forEach((token) => thumb.classList.toggle(token, isActive));
    THUMB_IDLE.forEach((token) => thumb.classList.toggle(token, !isActive));
  });
}

function show(state: LightboxState, overlay: HTMLElement): void {
  const link = state.images[state.index];
  if (link === undefined) {
    return;
  }
  const image = overlay.querySelector<HTMLImageElement>("[data-lightbox-image]");
  const caption = overlay.querySelector<HTMLElement>("[data-lightbox-caption]");
  const counter = overlay.querySelector<HTMLElement>("[data-lightbox-counter]");
  if (image !== null) {
    image.src = link.href;
    image.alt = link.dataset.caption ?? "";
  }
  if (caption !== null) {
    caption.textContent = link.dataset.caption ?? "";
  }
  if (counter !== null) {
    counter.textContent = `${state.index + 1} / ${state.images.length}`;
  }
  markActiveThumb(state.thumbs, state.index);
  overlay.hidden = false;
}

/** Podłącza lightbox, jeśli na stronie jest galeria. */
export function initLightbox(root: ParentNode): void {
  const overlay = root.querySelector<HTMLElement>("[data-lightbox]");
  if (overlay === null) {
    return;
  }
  const images = Array.from(root.querySelectorAll<HTMLAnchorElement>("[data-lightbox-open]"));
  if (images.length === 0) {
    return;
  }
  const thumbs = Array.from(overlay.querySelectorAll<HTMLElement>("[data-lightbox-thumb]"));
  const state: LightboxState = { images, thumbs, index: 0 };

  const step = (delta: number): void => {
    state.index = nextIndex(state.index, delta, images.length);
    show(state, overlay);
  };

  images.forEach((link, position) => {
    link.addEventListener("click", (event: MouseEvent) => {
      event.preventDefault();
      state.index = position;
      show(state, overlay);
    });
  });
  thumbs.forEach((thumb, position) => {
    thumb.addEventListener("click", () => {
      state.index = position;
      show(state, overlay);
    });
  });

  // Kliknięcie w tło zamyka podgląd, kliknięcie w samo zdjęcie nie — tak jak
  // w szablonie, gdzie panel przechwytuje zdarzenie.
  overlay.addEventListener("click", (event: MouseEvent) => {
    const panel = overlay.querySelector<HTMLElement>("[data-lightbox-panel]");
    const target = event.target;
    if (panel !== null && target instanceof Node && panel.contains(target)) {
      return;
    }
    overlay.hidden = true;
  });
  overlay.querySelector<HTMLElement>("[data-lightbox-close]")?.addEventListener("click", () => {
    overlay.hidden = true;
  });
  overlay.querySelector<HTMLElement>("[data-lightbox-prev]")?.addEventListener("click", () => {
    step(-1);
  });
  overlay.querySelector<HTMLElement>("[data-lightbox-next]")?.addEventListener("click", () => {
    step(1);
  });
  document.addEventListener("keydown", (event: KeyboardEvent) => {
    if (overlay.hidden) {
      return;
    }
    if (event.key === "Escape") {
      overlay.hidden = true;
    }
    if (event.key === "ArrowLeft") {
      step(-1);
    }
    if (event.key === "ArrowRight") {
      step(1);
    }
  });
}
