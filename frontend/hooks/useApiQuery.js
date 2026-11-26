"use client";

import { useCallback, useEffect, useState } from "react";
import { apiErrorMessage } from "@/lib/utils";

/**
 * Fetch data from a service function with loading / error / reload handling.
 *   const { data, error, loading, reload } = useApiQuery(addressService.list);
 * `fetcher` must be stable (a service method or a useCallback); a new fetcher triggers a refetch.
 * While refetching, the previous `data` stays visible and `loading` is true.
 */
export function useApiQuery(fetcher, { enabled = true } = {}) {
  const [nonce, setNonce] = useState(0);
  const [state, setState] = useState({ data: null, error: null, fetcher: null, nonce: -1 });

  useEffect(() => {
    if (!enabled) return undefined;
    let active = true;
    fetcher()
      .then((data) => active && setState({ data, error: null, fetcher, nonce }))
      .catch((e) => active && setState((s) => ({ ...s, error: apiErrorMessage(e), fetcher, nonce })));
    return () => {
      active = false;
    };
  }, [fetcher, enabled, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const loading = enabled && (state.fetcher !== fetcher || state.nonce !== nonce);
  return { data: state.data, error: state.error, loading, reload };
}
