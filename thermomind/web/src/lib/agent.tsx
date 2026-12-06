// Stan agenta (/api/status) współdzielony przez całą aplikację — jedno odpytywanie zamiast wielu.
import { createContext, useContext, type ReactNode } from "react";
import { useApi } from "./hooks";
import type { AgentStatus } from "./types";

interface AgentCtx {
  status: AgentStatus | null;
  error: string | null;
  reload: () => Promise<void>;
}

const Ctx = createContext<AgentCtx>({ status: null, error: null, reload: async () => {} });

export function AgentProvider({ children }: { children: ReactNode }) {
  const { data, error, reload } = useApi<AgentStatus>("/api/status", 10000);
  return <Ctx.Provider value={{ status: data, error, reload }}>{children}</Ctx.Provider>;
}

export const useAgent = () => useContext(Ctx);
