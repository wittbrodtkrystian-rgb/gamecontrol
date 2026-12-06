import { describe, expect, it, vi } from "vitest";
import { HISTORY_POINTS, TelemetryStore } from "./telemetry";
import type { Reading, Snapshot } from "./types";

const r = (id: string, value: number | null): Reading => ({
  id, component: "cpu", kind: "temperature", label: id, value, unit: "°C", source: "test", hardware: null, quality: "measured",
});
const snap = (ts: number, readings: Reading[]): Snapshot => ({ ts, mode: "live", readings, stats: {}, adapters: [] });

describe("TelemetryStore", () => {
  it("powiadamia tylko subskrybentów zmienionej metryki", () => {
    const s = new TelemetryStore();
    const a = vi.fn(), b = vi.fn();
    s.subscribeMetric("cpu.temp", a);
    s.subscribeMetric("gpu.temp", b);
    s.ingest(snap(1, [r("cpu.temp", 50), r("gpu.temp", 40)]));
    s.ingest(snap(2, [r("cpu.temp", 51), r("gpu.temp", 40)]));
    expect(a).toHaveBeenCalledTimes(2);
    expect(b).toHaveBeenCalledTimes(1);
  });
  it("brak odczytu (None) nie trafia do historii, zniknięcie czujnika = brak danych", () => {
    const s = new TelemetryStore();
    s.ingest(snap(1, [r("cpu.temp", null)]));
    expect(s.series("cpu.temp")).toEqual([]);
    expect(s.view("cpu.temp").reading?.value).toBeNull();
    s.ingest(snap(2, []));
    expect(s.view("cpu.temp").reading).toBeNull();
  });
  it("historia jest ograniczona i w milisekundach", () => {
    const s = new TelemetryStore();
    for (let i = 0; i < HISTORY_POINTS + 50; i++) s.ingest(snap(i, [r("cpu.temp", i)]));
    const h = s.series("cpu.temp");
    expect(h.length).toBe(HISTORY_POINTS);
    expect(h[h.length - 1]).toEqual([(HISTORY_POINTS + 49) * 1000, HISTORY_POINTS + 49]);
  });
  it("w tle nie emituje, po powrocie nadrabia jednym powiadomieniem", () => {
    const s = new TelemetryStore();
    const a = vi.fn();
    s.subscribeMetric("cpu.temp", a);
    s.setHidden(true);
    s.ingest(snap(1, [r("cpu.temp", 50)]));
    s.ingest(snap(2, [r("cpu.temp", 52)]));
    expect(a).not.toHaveBeenCalled();
    s.setHidden(false);
    expect(a).toHaveBeenCalledTimes(1);
    expect(s.view("cpu.temp").reading?.value).toBe(52);
  });
  it("ids filtruje po prefiksie", () => {
    const s = new TelemetryStore();
    s.ingest(snap(1, [r("storage.nvme0.temp", 40), r("storage.sda.temp", 30), r("cpu.temp", 50)]));
    expect(s.ids("storage.")).toEqual(["storage.nvme0.temp", "storage.sda.temp"]);
  });
});

describe("TelemetryStore.seed", () => {
  it("dokleja tylko starsze punkty przed bieżącą historią", () => {
    const s = new TelemetryStore();
    s.ingest(snap(100, [r("cpu.temp", 60)]));
    s.seed("cpu.temp", [[98, 58], [99, 59], [100, 999], [101, 999]]);
    expect(s.series("cpu.temp")).toEqual([[98000, 58], [99000, 59], [100000, 60]]);
  });
});
