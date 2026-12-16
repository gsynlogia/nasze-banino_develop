/**
 * Suwak widełek cenowych w filtrach wyszukiwarki.
 *
 * Odpowiednik komponentu `PriceRangeSlider` z szablonu React. Dwa zakresy
 * pilnują, by dolny uchwyt nie przeskoczył górnego, a wartości trafiają do
 * adresu URL — filtr da się podać linkiem i sprawdzić testem.
 */

/** Stan i zachowanie jednego suwaka. Kształt czytany przez Alpine w szablonie. */
interface PriceRangeState {
  low: number;
  high: number;
  readonly max: number;
  readonly step: number;
  lowPercent(): number;
  highPercent(): number;
  highRemainder(): number;
  lowLabel(): string;
  highLabel(): string;
  clampLow(): void;
  clampHigh(): void;
}

/** Formatuje liczbę po polsku — spacja jako separator tysięcy. */
export function formatAmount(value: number): string {
  return value.toLocaleString("pl-PL");
}

/**
 * Buduje stan suwaka.
 *
 * `low` nigdy nie zbliża się do `high` bliżej niż o jeden krok — bez tego oba
 * uchwyty da się nasunąć na siebie i zakres traci sens.
 */
export function createPriceRange(
  low: number,
  high: number,
  max: number,
  step: number,
): PriceRangeState {
  return {
    low,
    high,
    max,
    step,
    lowPercent(): number {
      return (this.low / this.max) * 100;
    },
    highPercent(): number {
      return (this.high / this.max) * 100;
    },
    highRemainder(): number {
      return 100 - (this.high / this.max) * 100;
    },
    lowLabel(): string {
      return this.low === 0 ? "Dowolna" : formatAmount(this.low);
    },
    highLabel(): string {
      return this.high >= this.max ? "Bez limitu" : formatAmount(this.high);
    },
    clampLow(): void {
      this.low = Math.max(0, Math.min(this.low, this.high - this.step));
    },
    clampHigh(): void {
      this.high = Math.min(this.max, Math.max(this.high, this.low + this.step));
    },
  };
}
