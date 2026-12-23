import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError, type AccountInfo } from "./api";

interface AccountContextValue {
  account: AccountInfo | null;
  loading: boolean;
  refresh: (signal?: AbortSignal) => Promise<AccountInfo | null>;
  setAccount: (next: AccountInfo | null) => void;
}

const AccountContext = createContext<AccountContextValue>({
  account: null,
  loading: true,
  refresh: async () => null,
  setAccount: () => undefined,
});

export function AccountProvider({ children }: { children: ReactNode }) {
  const [account, setAccount] = useState<AccountInfo | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async (signal?: AbortSignal): Promise<AccountInfo | null> => {
    try {
      const next = await api.account(signal);
      if (!signal?.aborted) setAccount(next);
      return next;
    } catch (reason) {
      if (signal?.aborted) return null;
      if (reason instanceof ApiError && [401, 403].includes(reason.status)) {
        setAccount(null);
        return null;
      }
      throw reason;
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal)
      .catch(() => {
        /* surface errors on pages that explicitly manage account state */
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [refresh]);

  const value = useMemo(
    () => ({ account, loading, refresh, setAccount }),
    [account, loading, refresh],
  );

  return <AccountContext.Provider value={value}>{children}</AccountContext.Provider>;
}

export function useAccount() {
  return useContext(AccountContext);
}
