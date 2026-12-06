import { describe, expect, it } from "vitest";
import { cycleSize, defaultLayout, loadLayout, move, reconcile, saveLayout, setVisible, shift, STORAGE_KEY } from "./layout";

const defs = [
  { id: "a", defaultSize: "m" as const },
  { id: "b", defaultSize: "l" as const, minSize: "m" as const },
  { id: "c", defaultSize: "s" as const },
];

describe("layout", () => {
  it("reconcile dopisuje nowe widżety i usuwa nieznane", () => {
    const r = reconcile([{ id: "c", size: "xl", visible: false }, { id: "zzz", size: "s", visible: true }], defs);
    expect(r.map((w) => w.id)).toEqual(["c", "a", "b"]);
    expect(r[0]).toEqual({ id: "c", size: "xl", visible: false });
  });
  it("reconcile odrzuca nieprawidłowy rozmiar", () => {
    // @ts-expect-error — celowo uszkodzony zapis
    expect(reconcile([{ id: "a", size: "huge", visible: true }], defs)[0].size).toBe("m");
  });
  it("move i shift zmieniają kolejność, shift pomija ukryte", () => {
    const l = defaultLayout(defs);
    expect(move(l, "c", "a").map((w) => w.id)).toEqual(["c", "a", "b"]);
    const hidden = setVisible(l, "b", false);
    expect(shift(hidden, "a", 1).map((w) => w.id)).toEqual(["b", "c", "a"]);
    expect(shift(l, "a", -1)).toBe(l);
  });
  it("cycleSize respektuje rozmiar minimalny", () => {
    let l = defaultLayout(defs);
    const seen: string[] = [];
    for (let i = 0; i < 4; i++) {
      l = cycleSize(l, "b", "m");
      seen.push(l[1].size);
    }
    expect(seen).toEqual(["xl", "m", "l", "xl"]);
  });
  it("zapis i odczyt z magazynu, uszkodzony JSON → układ domyślny", () => {
    const mem = new Map<string, string>();
    const st = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) };
    saveLayout(setVisible(defaultLayout(defs), "a", false), st);
    expect(loadLayout(defs, st)[0].visible).toBe(false);
    mem.set(STORAGE_KEY, "{nie-json");
    expect(loadLayout(defs, st)).toEqual(defaultLayout(defs));
  });
});
