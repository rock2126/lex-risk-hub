import { useSyncExternalStore } from "react";

let pending = 0;
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

const isPending = () => pending > 0;

export function useApiPending() {
  return useSyncExternalStore(subscribe, isPending);
}

export async function trackRequest<T>(request: () => Promise<T>) {
  pending++;
  try {
    if (pending === 1) listeners.forEach((notify) => notify());
    return await request();
  } finally {
    pending--;
    if (pending === 0) listeners.forEach((notify) => notify());
  }
}
