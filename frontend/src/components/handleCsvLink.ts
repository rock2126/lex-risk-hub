import type { MouseEvent } from "react";
import { downloadCsv } from "../api/client";

export function handleCsvLink(
  event: MouseEvent,
  onError: (error: unknown) => void,
) {
  if (
    event.defaultPrevented ||
    event.button !== 0 ||
    event.metaKey ||
    event.ctrlKey ||
    event.altKey ||
    event.shiftKey
  )
    return;
  const link =
    event.target instanceof Element
      ? event.target.closest<HTMLAnchorElement>("a[href]")
      : null;
  if (!link || (link.target && link.target !== "_self")) return;
  const url = new URL(link.href);
  if (
    url.origin !== location.origin ||
    !url.pathname.startsWith("/api/") ||
    !/[/.]csv$/.test(url.pathname)
  )
    return;
  event.preventDefault();
  void downloadCsv(url).catch(onError);
}
