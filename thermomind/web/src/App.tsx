import { KeyRound } from "lucide-react";
import { lazy, Suspense, useEffect, useState } from "react";
import { Shell } from "./components/layout/Shell";
import { EmptyState, Panel } from "./components/ui/primitives";
import { ToastProvider } from "./components/ui/Toast";
import { AgentProvider } from "./lib/agent";
import { getToken, onAuthError } from "./lib/api";
import { useRoute } from "./lib/hooks";
import { PrefsProvider, usePrefs } from "./lib/prefs";
import { telemetry } from "./lib/telemetry";
import { Dashboard } from "./pages/Dashboard";

// Rzadziej używane strony ładowane leniwie — mniejszy pakiet startowy.
const Doctor = lazy(() => import("./pages/Doctor").then((m) => ({ default: m.Doctor })));
const BlackBox = lazy(() => import("./pages/BlackBox").then((m) => ({ default: m.BlackBox })));
const Gaming = lazy(() => import("./pages/Gaming").then((m) => ({ default: m.Gaming })));
const Health = lazy(() => import("./pages/Health").then((m) => ({ default: m.Health })));
const Audio = lazy(() => import("./pages/Audio").then((m) => ({ default: m.Audio })));
const Remote = lazy(() => import("./pages/Remote").then((m) => ({ default: m.Remote })));
const Settings = lazy(() => import("./pages/Settings").then((m) => ({ default: m.Settings })));

function AuthScreen() {
  const { t } = usePrefs();
  return (
    <div className="grid min-h-dvh place-items-center p-6">
      <div className="tm-backdrop" aria-hidden />
      <Panel className="max-w-lg">
        <EmptyState icon={KeyRound} title={t("auth.title")} body={t("auth.body")} />
        <pre className="mt-2 overflow-x-auto rounded-[12px] border border-line bg-bg/60 p-3 font-[family-name:var(--font-mono)] text-[11.5px] text-muted">python -m thermomind_agent --print-token</pre>
      </Panel>
    </div>
  );
}

function Router() {
  const [route, go] = useRoute();
  const { t } = usePrefs();
  const [authFailed, setAuthFailed] = useState(!getToken());

  useEffect(() => {
    const off = onAuthError(() => setAuthFailed(true));
    return () => void off();
  }, []);
  useEffect(() => {
    if (authFailed) return;
    telemetry.connect();
    const vis = () => telemetry.setHidden(document.visibilityState !== "visible");
    document.addEventListener("visibilitychange", vis);
    vis();
    return () => {
      document.removeEventListener("visibilitychange", vis);
      telemetry.disconnect();
    };
  }, [authFailed]);
  useEffect(() => {
    const key = route === "/" ? "nav.dashboard" : (`nav.${route.slice(1).split("/")[0]}` as const);
    document.title = `${t(key as Parameters<typeof t>[0]) ?? ""} · ThermoMind AI`;
  }, [route, t]);

  if (authFailed) return <AuthScreen />;

  const page = (() => {
    if (route === "/") return <Dashboard go={go} />;
    if (route.startsWith("/doctor")) return <Doctor go={go} />;
    if (route.startsWith("/blackbox")) return <BlackBox />;
    if (route.startsWith("/gaming")) return <Gaming />;
    if (route.startsWith("/health")) return <Health />;
    if (route.startsWith("/audio")) return <Audio />;
    if (route.startsWith("/remote")) return <Remote />;
    if (route.startsWith("/settings")) return <Settings />;
    return <Dashboard go={go} />;
  })();

  return (
    <AgentProvider>
      <Shell route={route} go={go}>
        <Suspense fallback={<p className="py-10 text-center text-[13px] text-faint">{t("common.loading")}</p>}>{page}</Suspense>
      </Shell>
    </AgentProvider>
  );
}

export function App() {
  return (
    <PrefsProvider>
      <ToastProvider>
        <Router />
      </ToastProvider>
    </PrefsProvider>
  );
}
