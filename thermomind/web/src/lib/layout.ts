// Układ dashboardu: kolejność, rozmiar i widoczność widżetów (czyste funkcje + zapis w localStorage).

export type WidgetSize = "s" | "m" | "l" | "xl";
export const SIZES: WidgetSize[] = ["s", "m", "l", "xl"];

export interface WidgetState {
  id: string;
  size: WidgetSize;
  visible: boolean;
}

export interface WidgetDef {
  id: string;
  defaultSize: WidgetSize;
  minSize?: WidgetSize;
}

export const STORAGE_KEY = "tm.layout.v1";

export function defaultLayout(defs: WidgetDef[]): WidgetState[] {
  return defs.map((d) => ({ id: d.id, size: d.defaultSize, visible: true }));
}

/** Scala zapisany układ z bieżącą listą widżetów (nowe dopisuje, nieistniejące usuwa). */
export function reconcile(saved: WidgetState[] | null, defs: WidgetDef[]): WidgetState[] {
  if (!saved || !Array.isArray(saved)) return defaultLayout(defs);
  const known = new Map(defs.map((d) => [d.id, d]));
  const out = saved
    .filter((w) => w && known.has(w.id))
    .map((w) => ({ id: w.id, size: SIZES.includes(w.size) ? w.size : known.get(w.id)!.defaultSize, visible: w.visible !== false }));
  for (const d of defs) if (!out.some((w) => w.id === d.id)) out.push({ id: d.id, size: d.defaultSize, visible: true });
  return out;
}

export function move(layout: WidgetState[], fromId: string, toId: string): WidgetState[] {
  const from = layout.findIndex((w) => w.id === fromId);
  const to = layout.findIndex((w) => w.id === toId);
  if (from < 0 || to < 0 || from === to) return layout;
  const next = [...layout];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return next;
}

export function shift(layout: WidgetState[], id: string, delta: -1 | 1): WidgetState[] {
  const visible = layout.filter((w) => w.visible);
  const i = visible.findIndex((w) => w.id === id);
  const j = i + delta;
  if (i < 0 || j < 0 || j >= visible.length) return layout;
  return move(layout, id, visible[j].id);
}

export function cycleSize(layout: WidgetState[], id: string, minSize: WidgetSize = "s"): WidgetState[] {
  const allowed = SIZES.slice(SIZES.indexOf(minSize));
  return layout.map((w) => (w.id === id ? { ...w, size: allowed[(allowed.indexOf(w.size) + 1) % allowed.length] ?? allowed[0] } : w));
}

export function setVisible(layout: WidgetState[], id: string, visible: boolean): WidgetState[] {
  return layout.map((w) => (w.id === id ? { ...w, visible } : w));
}

export function loadLayout(defs: WidgetDef[], storage: Pick<Storage, "getItem"> = localStorage): WidgetState[] {
  try {
    return reconcile(JSON.parse(storage.getItem(STORAGE_KEY) ?? "null"), defs);
  } catch {
    return defaultLayout(defs);
  }
}

export function saveLayout(layout: WidgetState[], storage: Pick<Storage, "setItem"> = localStorage): void {
  storage.setItem(STORAGE_KEY, JSON.stringify(layout));
}

export const SPAN: Record<WidgetSize, string> = {
  s: "col-span-12 sm:col-span-6 xl:col-span-3",
  m: "col-span-12 sm:col-span-6 xl:col-span-4",
  l: "col-span-12 xl:col-span-6",
  xl: "col-span-12",
};
