"""Sugestie ustawień graficznych — heurystyki na podstawie metryk sesji (oznaczane w UI jako heurystyczne)."""
from __future__ import annotations

S = {
    "cpu_bound": {
        "pl": ("Gra ograniczona przez CPU", "Obniż ustawienia obciążające procesor: zasięg widzenia, gęstość NPC/tłumu, jakość fizyki. "
               "Rozdzielczość i ustawienia GPU możesz podnieść bez utraty FPS. Generowanie klatek zwiększy płynność kosztem opóźnienia."),
        "en": ("CPU-bound game", "Lower CPU-heavy settings: view distance, NPC/crowd density, physics quality. You can raise resolution and "
               "GPU settings without losing FPS. Frame generation increases smoothness at the cost of latency."),
    },
    "gpu_bound": {
        "pl": ("Gra ograniczona przez GPU", "Włącz skalowanie DLSS/FSR/XeSS (tryb Jakość) lub obniż cienie, efekty wolumetryczne i ray tracing."),
        "en": ("GPU-bound game", "Enable DLSS/FSR/XeSS upscaling (Quality mode) or lower shadows, volumetrics and ray tracing."),
    },
    "vram": {
        "pl": ("Brakuje pamięci VRAM", "Obniż jakość tekstur o jeden poziom i ogranicz ray tracing — to zwykle usuwa przycięcia związane z VRAM."),
        "en": ("VRAM is running out", "Lower texture quality one step and reduce ray tracing — this usually removes VRAM-related stutter."),
    },
    "stutter": {
        "pl": ("Nierówny czas klatki", "Ustaw limit FPS nieco poniżej wartości 1% Low ({cap} FPS) — wyrówna to frametime. "
               "Upewnij się, że gra jest na dysku SSD, a pamięć podręczna shaderów jest włączona."),
        "en": ("Uneven frametimes", "Cap FPS slightly below the 1% Low value ({cap} FPS) to even out frametimes. "
               "Make sure the game is on an SSD and the shader cache is enabled."),
    },
    "above_target": {
        "pl": ("FPS znacznie powyżej celu profilu", "Średnio {avg} FPS przy celu {target} FPS — limit FPS obniży temperatury, hałas i pobór mocy."),
        "en": ("FPS well above the profile target", "Average {avg} FPS vs a {target} FPS target — an FPS cap lowers temperatures, noise and power."),
    },
    "hot": {
        "pl": ("Wysokie temperatury podczas gry", "Maks. temperatura {part}: {temp:.0f} °C. Limit FPS lub lepszy przepływ powietrza zmniejszy obciążenie termiczne."),
        "en": ("High temperatures while gaming", "{part} max temperature: {temp:.0f} °C. An FPS cap or better airflow reduces thermal load."),
    },
}


def suggest(stats: dict | None, telemetry: dict, lang: str = "pl", target_fps: int | None = None) -> list[dict]:
    lang = lang if lang in ("pl", "en") else "pl"
    out = []

    def add(key: str, **kw) -> None:
        title, detail = S[key][lang]
        out.append({"id": key, "title": title, "detail": detail.format(**kw), "heuristic": True})

    gpu = telemetry.get("gpu.load", {}).get("avg")
    core = telemetry.get("cpu.load_max_core", {}).get("p90")
    vram = telemetry.get("gpu.vram_load", {}).get("p90")
    if vram is not None and vram >= 95:
        add("vram")
    if gpu is not None and core is not None and gpu < 80 and core >= 90:
        add("cpu_bound")
    elif gpu is not None and gpu >= 95:
        add("gpu_bound")
    if stats and stats.get("stutter_pct", 0) >= 0.5 and stats.get("p1_low_fps"):
        add("stutter", cap=int(stats["p1_low_fps"] * 0.95))
    if stats and target_fps and stats.get("avg_fps") and stats["avg_fps"] > target_fps * 1.3:
        add("above_target", avg=int(stats["avg_fps"]), target=target_fps)
    for m, part in (("gpu.temp", "GPU"), ("cpu.temp", "CPU")):
        mx = telemetry.get(m, {}).get("max")
        if mx is not None and mx >= (83 if m == "gpu.temp" else 90):
            add("hot", part=part, temp=mx)
            break
    return out
