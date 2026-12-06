// Magazyn telemetrii poza Reactem: jedno połączenie WebSocket, bufor historii per metryka
// i subskrypcje per metryka — komponent renderuje się tylko, gdy zmieni się JEGO wartość.
import { useEffect, useState, useSyncExternalStore } from "react";
import { api, wsUrl } from "./api";
import type { MetricStats, Reading, Snapshot } from "./types";

export const HISTORY_POINTS = 300;

export interface MetricView {
  reading: Reading | null;
  stats: MetricStats | null;
}

export type ConnState = "connecting" | "open" | "closed";

const EMPTY: MetricView = { reading: null, stats: null };

export class TelemetryStore {
  snapshot: Snapshot | null = null;
  conn: ConnState = "connecting";
  private views = new Map<string, MetricView>();
  private history = new Map<string, { t: number[]; v: number[] }>();
  private metricSubs = new Map<string, Set<() => void>>();
  private globalSubs = new Set<() => void>();
  private ws: WebSocket | null = null;
  private retry = 0;
  private hidden = false;
  private pending = false;
  private stopped = false;
  version = 0;

  ingest(snap: Snapshot): void {
    this.snapshot = snap;
    const changed: string[] = [];
    const seen = new Set<string>();
    for (const r of snap.readings) {
      seen.add(r.id);
      const st = snap.stats[r.id] ?? null;
      const prev = this.views.get(r.id);
      if (!prev || prev.reading?.value !== r.value || prev.stats?.n !== st?.n || prev.stats?.min !== st?.min || prev.stats?.max !== st?.max) {
        this.views.set(r.id, { reading: r, stats: st });
        changed.push(r.id);
      }
      if (r.value !== null) {
        let h = this.history.get(r.id);
        if (!h) this.history.set(r.id, (h = { t: [], v: [] }));
        h.t.push(snap.ts);
        h.v.push(r.value);
        if (h.t.length > HISTORY_POINTS) {
          h.t.splice(0, h.t.length - HISTORY_POINTS);
          h.v.splice(0, h.v.length - HISTORY_POINTS);
        }
      }
    }
    for (const id of this.views.keys()) {
      if (!seen.has(id)) {
        this.views.delete(id); // czujnik zniknął → komponent pokaże „brak danych”
        changed.push(id);
      }
    }
    this.version++;
    if (this.hidden) {
      this.pending = true; // karta w tle: nie renderujemy, nadrobimy po powrocie
      return;
    }
    this.emit(changed);
  }

  private emit(changed: string[] | null): void {
    if (changed === null) this.metricSubs.forEach((s) => s.forEach((f) => f()));
    else for (const id of changed) this.metricSubs.get(id)?.forEach((f) => f());
    this.globalSubs.forEach((f) => f());
  }

  view(id: string): MetricView {
    return this.views.get(id) ?? EMPTY;
  }

  ids(prefix: string): string[] {
    return [...this.views.keys()].filter((k) => k.startsWith(prefix)).sort();
  }

  series(id: string): [number, number][] {
    const h = this.history.get(id);
    return h ? h.t.map((t, i) => [t * 1000, h.v[i]]) : [];
  }

  /** Uzupełnia bufor o wcześniejszą historię z bazy agenta (np. po przeładowaniu strony). ts w sekundach. */
  seed(id: string, points: [number, number][]): void {
    const h = this.history.get(id) ?? { t: [], v: [] };
    const first = h.t[0] ?? Infinity;
    const older = points.filter(([t]) => t < first);
    if (!older.length) return;
    h.t = [...older.map((p) => p[0]), ...h.t].slice(-HISTORY_POINTS);
    h.v = [...older.map((p) => p[1]), ...h.v].slice(-HISTORY_POINTS);
    this.history.set(id, h);
  }

  subscribeMetric(id: string, fn: () => void): () => void {
    let s = this.metricSubs.get(id);
    if (!s) this.metricSubs.set(id, (s = new Set()));
    s.add(fn);
    return () => s!.delete(fn);
  }

  subscribe(fn: () => void): () => void {
    this.globalSubs.add(fn);
    return () => this.globalSubs.delete(fn);
  }

  setHidden(hidden: boolean): void {
    this.hidden = hidden;
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify({ type: "visibility", hidden }));
    if (!hidden && this.pending) {
      this.pending = false;
      this.emit(null);
    }
  }

  connect(): void {
    this.stopped = false;
    this.conn = "connecting";
    this.emit([]);
    const ws = new WebSocket(wsUrl());
    this.ws = ws;
    ws.onopen = () => {
      this.retry = 0;
      this.conn = "open";
      ws.send(JSON.stringify({ type: "visibility", hidden: this.hidden }));
      this.emit([]);
    };
    ws.onmessage = (e) => {
      try {
        this.ingest(JSON.parse(e.data as string) as Snapshot);
      } catch {
        /* uszkodzona ramka — pomijamy */
      }
    };
    ws.onclose = () => {
      this.conn = "closed";
      this.emit([]);
      if (this.stopped) return;
      const delay = Math.min(15000, 500 * 2 ** this.retry++);
      setTimeout(() => this.connect(), delay);
    };
  }

  disconnect(): void {
    this.stopped = true;
    this.ws?.close();
  }
}

export const telemetry = new TelemetryStore();

export function useMetric(id: string): MetricView {
  return useSyncExternalStore(
    (fn) => telemetry.subscribeMetric(id, fn),
    () => telemetry.view(id),
  );
}

/** Ponowne renderowanie przy każdej próbce (dla list dynamicznych, np. dysków) — używać oszczędnie. */
export function useTelemetryVersion(): number {
  return useSyncExternalStore((fn) => telemetry.subscribe(fn), () => telemetry.version);
}

export function useConnection(): { conn: ConnState; mode: Snapshot["mode"] | null } {
  const conn = useSyncExternalStore((fn) => telemetry.subscribe(fn), () => telemetry.conn);
  const mode = useSyncExternalStore((fn) => telemetry.subscribe(fn), () => telemetry.snapshot?.mode ?? null);
  return { conn, mode };
}

/** Ciąg bitów dostępności metryk — ponowny render tylko, gdy czujnik pojawi się lub zniknie. */
export function useAvailability(ids: string[]): boolean[] {
  const key = useSyncExternalStore(
    (fn) => telemetry.subscribe(fn),
    () => ids.map((id) => (telemetry.view(id).reading?.value != null ? "1" : "0")).join(""),
  );
  return [...key].map((c) => c === "1");
}

/** Dynamiczna lista identyfikatorów o danym prefiksie (np. dyski, wentylatory). */
export function useIds(prefix: string, suffix = ""): string[] {
  const key = useSyncExternalStore(
    (fn) => telemetry.subscribe(fn),
    () => telemetry.ids(prefix).filter((i) => i.endsWith(suffix)).join("|"),
  );
  return key ? key.split("|") : [];
}

/** Historia z bufora w pamięci, odświeżana co `everyMs` (wykresy nie renderują się przy każdej próbce). */
export function useLiveSeries(ids: string[], everyMs = 2000): [number, number][][] {
  const key = ids.join(",");
  const read = () => key.split(",").map((id) => telemetry.series(id));
  const [data, setData] = useState(read);
  useEffect(() => {
    setData(read());
    let alive = true;
    api.get<{ series: Record<string, [number, number][]> }>(`/api/history?metrics=${encodeURIComponent(key)}&minutes=5&points=${HISTORY_POINTS}`)
      .then((r) => {
        if (!alive) return;
        for (const [id, pts] of Object.entries(r.series)) telemetry.seed(id, pts);
        setData(read());
      })
      .catch(() => { /* historia opcjonalna — wykres wypełni się na żywo */ });
    const t = setInterval(() => document.visibilityState === "visible" && setData(read()), everyMs);
    return () => {
      alive = false;
      clearInterval(t);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, everyMs]);
  return data;
}
