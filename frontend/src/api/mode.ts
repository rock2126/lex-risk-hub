export type DataMode = "demo" | "live";

export function dataMode(): DataMode {
  return new URLSearchParams(window.location.search).get("mode") === "demo"
    ? "demo"
    : "live";
}
export function apiUrl(path: string) {
  const url = new URL("/api" + path, window.location.origin);
  url.searchParams.set("mode", dataMode());
  return url.pathname + url.search;
}
export function changeMode(mode: DataMode, route: string) {
  const url = new URL(window.location.href);
  url.searchParams.set("mode", mode);
  url.hash = "/" + route;
  window.location.assign(url.toString());
}
