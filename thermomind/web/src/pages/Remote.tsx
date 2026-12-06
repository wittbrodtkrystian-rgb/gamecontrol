import { KeyRound, Lock, Radio, Bell, Eye, Cloud, Smartphone } from "lucide-react";
import { Chip, PageHeader, Panel } from "../components/ui/primitives";
import type { Key } from "../lib/i18n/pl";
import { usePrefs } from "../lib/prefs";

const ARCH: { key: Key; icon: typeof Lock }[] = [
  { key: "remote.arch1", icon: KeyRound }, { key: "remote.arch2", icon: Lock }, { key: "remote.arch3", icon: Radio },
  { key: "remote.arch4", icon: Bell }, { key: "remote.arch5", icon: Eye }, { key: "remote.arch6", icon: Cloud },
];

/** Strona informacyjna — funkcja planowana, bez nieaktywnych przycisków udających działanie. */
export function Remote() {
  const { t } = usePrefs();
  return (
    <div className="space-y-4">
      <PageHeader title={t("remote.title")} subtitle={t("remote.subtitle")} />
      <Panel title={t("remote.title")} icon={Smartphone} actions={<Chip>{t("common.planned")}</Chip>}>
        <p className="text-[13px] text-fg/85">{t("remote.status")}</p>
        <p className="mt-2 text-[12.5px] text-muted">{t("remote.tiers")}</p>
      </Panel>
      <Panel title={t("remote.archTitle")} icon={Lock}>
        <ul className="grid gap-3 md:grid-cols-2">
          {ARCH.map((a) => (
            <li key={a.key} className="flex items-start gap-3 rounded-[14px] border border-line bg-surface p-3.5">
              <a.icon size={17} strokeWidth={1.7} className="mt-0.5 shrink-0 text-accent" aria-hidden />
              <span className="text-[12.5px] text-fg/85">{t(a.key)}</span>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
