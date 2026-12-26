import { createContext, useContext, useEffect } from "react";
import { useResource } from "./client";

export interface Policy {
  timezone: string;
  retentionDays: number;
  refreshSec: number;
  stormLimitPerMin: number;
  frontendPush: boolean;
  sound: boolean;
  desktopNotify: boolean;
  revision: number;
}
export const PolicyContext = createContext<Policy | undefined>(undefined);

export function usePolicy() {
  return useContext(PolicyContext);
}

// Mounted once per signed-in shell. Mode switches reload the document.
export function useSessionPolicy() {
  const resource = useResource<Policy>("/session/policy");
  useEffect(() => {
    window.addEventListener("policy-updated", resource.reload);
    return () => window.removeEventListener("policy-updated", resource.reload);
  }, [resource.reload]);
  return resource.data;
}
