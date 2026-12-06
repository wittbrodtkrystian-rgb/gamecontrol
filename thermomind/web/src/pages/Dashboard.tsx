import { AnimatePresence, LayoutGroup, motion } from "framer-motion";
import { ChevronDown, ChevronUp, EyeOff, GripVertical, Maximize2, Plus, RotateCcw, SlidersHorizontal, Check, Eraser } from "lucide-react";
import { useEffect, useState } from "react";
import { WIDGETS } from "../components/dashboard/widgets";
import { Button, IconButton, PageHeader, Panel, cx } from "../components/ui/primitives";
import { useToast } from "../components/ui/Toast";
import { api } from "../lib/api";
import { cycleSize, defaultLayout, loadLayout, move, saveLayout, setVisible, shift, SPAN, type WidgetState } from "../lib/layout";
import { usePrefs } from "../lib/prefs";
import { useAgent } from "../lib/agent";
import { fmtTime } from "../lib/format";

const DEFS = WIDGETS.map((w) => ({ id: w.id, defaultSize: w.defaultSize, minSize: w.minSize }));
const META = new Map(WIDGETS.map((w) => [w.id, w]));

export function Dashboard({ go }: { go: (p: string) => void }) {
  const { t, locale } = usePrefs();
  const toast = useToast();
  const { status, reload } = useAgent();
  const [layout, setLayout] = useState<WidgetState[]>(() => loadLayout(DEFS));
  const [editing, setEditing] = useState(false);
  const [dragId, setDragId] = useState<string | null>(null);

  useEffect(() => saveLayout(layout), [layout]);

  const resetStats = async () => {
    try {
      await api.post("/api/stats/reset");
      toast(t("dash.statsReset"));
      reload();
    } catch (e) {
      toast(`${t("common.error")}: ${(e as Error).message}`, "critical");
    }
  };

  const hidden = layout.filter((w) => !w.visible);
  const visible = layout.filter((w) => w.visible);

  return (
    <div>
      <PageHeader
        title={t("dash.title")}
        subtitle={status?.stats_since ? `${t("dash.subtitle")} · ${t("dash.statsSince", { t: fmtTime(status.stats_since, locale) })}` : t("dash.subtitle")}
        actions={
          editing ? (
            <>
              <Button icon={RotateCcw} variant="ghost" onClick={() => setLayout(defaultLayout(DEFS))}>{t("dash.reset")}</Button>
              <Button icon={Check} variant="primary" onClick={() => setEditing(false)}>{t("dash.done")}</Button>
            </>
          ) : (
            <>
              <Button icon={Eraser} variant="ghost" onClick={resetStats}>{t("dash.resetStats")}</Button>
              <Button icon={SlidersHorizontal} onClick={() => setEditing(true)}>{t("dash.customize")}</Button>
            </>
          )
        }
      />

      <AnimatePresence>
        {editing && hidden.length > 0 && (
          <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="mb-4 overflow-hidden">
            <div className="flex flex-wrap items-center gap-2 rounded-[14px] border border-dashed border-line-strong p-3">
              <span className="text-[12px] text-muted">{t("dash.hidden")}:</span>
              {hidden.map((w) => {
                const m = META.get(w.id)!;
                return (
                  <Button key={w.id} size="sm" icon={Plus} onClick={() => setLayout((l) => setVisible(l, w.id, true))}>{t(m.titleKey)}</Button>
                );
              })}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      <LayoutGroup>
        <div className="grid grid-cols-12 gap-4">
          {visible.map((w, idx) => {
            const m = META.get(w.id)!;
            return (
              <motion.div
                key={w.id}
                layout="position"
                transition={{ type: "spring", bounce: 0.1, duration: 0.45 }}
                className={cx(SPAN[w.size], "min-w-0")}
              >
                <div
                  className={cx("h-full", editing && "cursor-grab", dragId === w.id && "opacity-50")}
                  draggable={editing}
                  onDragStart={(e) => {
                    e.dataTransfer.setData("text/plain", w.id);
                    setDragId(w.id);
                  }}
                  onDragEnd={() => setDragId(null)}
                  onDragOver={(e) => editing && e.preventDefault()}
                  onDrop={(e) => {
                    e.preventDefault();
                    if (dragId) setLayout((l) => move(l, dragId, w.id));
                    setDragId(null);
                  }}
                >
                <Panel
                  className={cx("h-full", editing && "ring-1 ring-accent/25")}
                  title={t(m.titleKey)}
                  icon={m.icon}
                  actions={
                    editing ? (
                      <>
                        <span className="hidden text-faint sm:inline" title={t("dash.drag")}><GripVertical size={15} aria-hidden /></span>
                        <IconButton icon={ChevronUp} label={t("dash.moveUp")} disabled={idx === 0} onClick={() => setLayout((l) => shift(l, w.id, -1))} />
                        <IconButton icon={ChevronDown} label={t("dash.moveDown")} disabled={idx === visible.length - 1} onClick={() => setLayout((l) => shift(l, w.id, 1))} />
                        <IconButton icon={Maximize2} label={`${t("dash.resize")} (${w.size.toUpperCase()})`} onClick={() => setLayout((l) => cycleSize(l, w.id, m.minSize))} />
                        <IconButton icon={EyeOff} label={t("dash.hide")} onClick={() => setLayout((l) => setVisible(l, w.id, false))} />
                      </>
                    ) : undefined
                  }
                >
                  {m.render({ go })}
                </Panel>
                </div>
              </motion.div>
            );
          })}
        </div>
      </LayoutGroup>
    </div>
  );
}
