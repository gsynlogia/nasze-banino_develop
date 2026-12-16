/** Widżet pogody w nagłówku. Dane pochodzą z backendu, nie z zewnętrznej usługi. */

import type { WeatherPayload } from "../types/api";
import { getJson, hasExactKeys, isFiniteInteger, isRecord } from "./http";

const ENDPOINT = "/api/pogoda/";

/** Klucze kontraktu `WeatherPayload` — muszą zgadzać się z `api_contracts.py`. */
export const WEATHER_KEYS = [
  "available",
  "temperature",
  "windSpeed",
  "icon",
  "label",
  "condition",
] as const;

/** Strażnik typu: sprawdza, że odpowiedź ma dokładnie kształt kontraktu. */
export function isWeatherPayload(value: unknown): value is WeatherPayload {
  if (!isRecord(value) || !hasExactKeys(value, WEATHER_KEYS)) {
    return false;
  }
  const { available, temperature, windSpeed, icon, label, condition } = value;
  return (
    typeof available === "boolean" &&
    (temperature === null || isFiniteInteger(temperature)) &&
    (windSpeed === null || isFiniteInteger(windSpeed)) &&
    typeof icon === "string" &&
    typeof label === "string" &&
    typeof condition === "string"
  );
}

/** Wpisuje odczyt do widżetu. */
export function renderWeather(widget: HTMLElement, payload: WeatherPayload): void {
  if (!payload.available) {
    widget.hidden = true;
    return;
  }
  // Kształty ikon są już w drzewie strony — pokazujemy ten, który pasuje do odczytu.
  // Wpisywanie tu tekstu dawało napis „cloud-rain”, a wstawianie znaczników
  // z odpowiedzi HTTP przez `innerHTML` byłoby otwarciem drogi do wstrzyknięcia treści.
  for (const node of widget.querySelectorAll<HTMLElement>("[data-weather-icon]")) {
    node.hidden = node.dataset["weatherIcon"] !== payload.icon;
  }
  const temperatureNode = widget.querySelector<HTMLElement>("[data-weather-temperature]");
  const labelNode = widget.querySelector<HTMLElement>("[data-weather-label]");
  const conditionNode = widget.querySelector<HTMLElement>("[data-weather-condition]");
  const windNode = widget.querySelector<HTMLElement>("[data-weather-wind]");
  if (conditionNode !== null) {
    conditionNode.textContent = payload.condition;
  }
  if (temperatureNode !== null) {
    temperatureNode.textContent =
      payload.temperature === null ? "—" : `${payload.temperature}°C`;
  }
  if (labelNode !== null) {
    labelNode.textContent = payload.label;
  }
  if (windNode !== null) {
    windNode.textContent =
      payload.windSpeed === null ? "" : `Wiatr ${payload.windSpeed} km/h`;
  }
}

/** Odświeża widżet pogody, jeśli jest obecny na stronie. */
export function initWeatherWidget(root: ParentNode): void {
  const widget = root.querySelector<HTMLElement>("[data-weather-widget]");
  if (widget === null) {
    return;
  }
  void getJson(ENDPOINT)
    .then((data: unknown) => {
      if (isWeatherPayload(data)) {
        renderWeather(widget, data);
      }
    })
    .catch(() => {
      // Awaria odczytu nie może psuć nagłówka — zostaje wartość wyrenderowana serwerowo.
    });
}
