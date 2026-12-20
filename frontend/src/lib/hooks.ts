"use client";

// Reusable React hooks for loading data.

import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorMessage } from "./api";

// Same query type that api.get accepts.
type Query = Parameters<typeof api.get>[1];

/** GET a resource and track loading / error state. Re-fetches when path or query change. */
export function useFetch<T>(path: string | null, query?: Query) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  // A stable string for "what to fetch": a new query object with the same values does
  // not cause a refetch, while a real change does.
  const key = JSON.stringify([path, query]);
  // Id of the newest request. Older responses arriving late are ignored, so typing
  // quickly in a search box can never show results for an old search term.
  const latest = useRef(0);

  const load = useCallback(async () => {
    // path = null means "do not fetch yet" (e.g. a modal that is still closed).
    if (!path) return;
    const id = ++latest.current;
    setLoading(true);
    setError(null);
    try {
      const res = await api.get<T>(path, query);
      if (id === latest.current) setData(res);
    } catch (e) {
      if (id === latest.current) setError(errorMessage(e));
    } finally {
      if (id === latest.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  // Fetch on mount and whenever the key changes.
  useEffect(() => {
    load();
  }, [load]);

  // reload() refetches after a change (e.g. after saving a form).
  return { data, error, loading, reload: load, setData };
}

/** Debounce a fast-changing value (e.g. a search box). */
export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    // Only publish the value after it has stopped changing for `ms` milliseconds;
    // each new keystroke cancels the previous timer.
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}
