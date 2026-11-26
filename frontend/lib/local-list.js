"use client";

import { useSyncExternalStore } from "react";

/**
 * A small list of ids kept in localStorage and shared live between components (and tabs).
 * Storage can be unavailable (private mode, blocked): the list then simply lives in memory.
 */
export function createLocalList(key, max) {
  const listeners = new Set();
  let memory = [];
  let cachedRaw = null;
  let cached = [];

  const read = () => {
    try {
      const raw = window.localStorage.getItem(key);
      if (raw !== cachedRaw) {
        cachedRaw = raw;
        const parsed = raw ? JSON.parse(raw) : [];
        cached = Array.isArray(parsed) ? parsed.filter((x) => Number.isInteger(x)).slice(0, max) : [];
      }
      return cached;
    } catch {
      return memory;
    }
  };
  const write = (list) => {
    memory = list.slice(0, max);
    try {
      window.localStorage.setItem(key, JSON.stringify(memory));
    } catch {
      /* keep in memory */
    }
    listeners.forEach((l) => l());
  };
  const subscribe = (l) => {
    listeners.add(l);
    const onStorage = (e) => e.key === key && l();
    window.addEventListener("storage", onStorage);
    return () => {
      listeners.delete(l);
      window.removeEventListener("storage", onStorage);
    };
  };
  const EMPTY = [];
  return {
    get: read,
    set: write,
    add: (id) => write([id, ...read().filter((x) => x !== id)]),
    remove: (id) => write(read().filter((x) => x !== id)),
    clear: () => write([]),
    useList: () => useSyncExternalStore(subscribe, read, () => EMPTY),
  };
}

export const compareList = createLocalList("store.compare", 4);
export const recentList = createLocalList("store.recent", 12);
