import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, clearToken, describeError, getToken, SIGNED_OUT_EVENT, type Snapshot } from '../lib/api';

const POLL_MS = 5000;
const CACHE_KEY = 'bhubezi_reference';

/**
 * Polls GET /api/snapshot about every five seconds.
 *
 * The ETag is sent back as If-None-Match, so an unchanged network costs a tiny
 * 304 instead of the whole snapshot. Polling pauses while the tab is hidden.
 * Ranks and routes are cached so the price board still opens with no signal.
 */
export function useSnapshot(token: string | null) {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(() => loadCachedReference());
  const [error, setError] = useState<string | null>(null);
  const etagRef = useRef<string | null>(null);
  const inFlightRef = useRef<AbortController | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const fetchSnapshot = useCallback(async () => {
    inFlightRef.current?.abort();
    const controller = new AbortController();
    inFlightRef.current = controller;
    const headers: Record<string, string> = { Accept: 'application/json' };
    const current = getToken();
    if (current) headers.Authorization = `Bearer ${current}`;
    if (etagRef.current) headers['If-None-Match'] = etagRef.current;
    try {
      const response = await fetch('/api/snapshot', { headers, signal: controller.signal, cache: 'no-store' });
      if (response.status === 304) {
        setError(null);
        return;
      }
      if (response.status === 401 && current) {
        clearToken();
        window.dispatchEvent(new Event(SIGNED_OUT_EVENT));
        return;
      }
      if (!response.ok) {
        const body = await response.json().catch(() => null);
        throw new ApiError(response.status, describeError(response.status, body));
      }
      const body = (await response.json()) as Snapshot;
      etagRef.current = response.headers.get('ETag');
      setSnapshot(body);
      setError(null);
      saveCachedReference(body);
    } catch (err) {
      if ((err as Error).name === 'AbortError') return;
      setError(err instanceof ApiError ? err.message : describeError(0, null));
    } finally {
      if (inFlightRef.current === controller) inFlightRef.current = null;
    }
  }, []);

  /** Fetch now (after a change) and restart the polling clock. */
  const refresh = useCallback(async () => {
    if (timerRef.current) clearTimeout(timerRef.current);
    await fetchSnapshot();
  }, [fetchSnapshot]);

  // A new token means a different viewer: forget the old ETag and fetch at once.
  useEffect(() => {
    etagRef.current = null;
    let cancelled = false;

    const loop = async () => {
      if (cancelled) return;
      if (document.visibilityState === 'visible') await fetchSnapshot();
      if (!cancelled) timerRef.current = setTimeout(loop, POLL_MS);
    };
    const onVisible = () => {
      if (document.visibilityState === 'visible') {
        if (timerRef.current) clearTimeout(timerRef.current);
        void loop();
      }
    };

    void loop();
    document.addEventListener('visibilitychange', onVisible);
    window.addEventListener('online', onVisible);
    return () => {
      cancelled = true;
      if (timerRef.current) clearTimeout(timerRef.current);
      inFlightRef.current?.abort();
      document.removeEventListener('visibilitychange', onVisible);
      window.removeEventListener('online', onVisible);
    };
  }, [token, fetchSnapshot]);

  /** Apply a server response locally right away; the next poll confirms it. */
  const patch = useCallback((update: (current: Snapshot) => Snapshot) => {
    etagRef.current = null;
    setSnapshot(current => (current ? update(current) : current));
  }, []);

  return { snapshot, error, refresh, patch };
}

function loadCachedReference(): Snapshot | null {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    if (!raw) return null;
    const cached = JSON.parse(raw) as Pick<Snapshot, 'ranks' | 'routes' | 'rankStatuses'>;
    return {
      ranks: cached.ranks || [],
      routes: cached.routes || [],
      rankStatuses: cached.rankStatuses || [],
      pings: [],
      posts: [],
      faqs: [],
      suggestions: [],
      leaderboard: [],
      me: null,
      pendingDrivers: [],
      pendingMarshals: [],
      messages: [],
      marshals: [],
      activeDrivers: [],
    };
  } catch {
    return null;
  }
}

function saveCachedReference(snapshot: Snapshot): void {
  try {
    const { ranks, routes, rankStatuses } = snapshot;
    localStorage.setItem(CACHE_KEY, JSON.stringify({ ranks, routes, rankStatuses }));
  } catch {
    // Storage full or blocked: the app still works online.
  }
}
