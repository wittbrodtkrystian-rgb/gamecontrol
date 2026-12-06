import { describe, expect, it } from "vitest";
import { audioVerdict } from "./Audio";

describe("audioVerdict", () => {
  it("wymaga kilku sekund pomiaru", () => expect(audioVerdict({ peakDb: -6, rmsDb: -20, noiseDb: -60, clips: 0 }, 1)).toBe("idle"));
  it("przesterowanie ma pierwszeństwo", () => expect(audioVerdict({ peakDb: 0, rmsDb: -10, noiseDb: -30, clips: 10 }, 5)).toBe("clip"));
  it("za cicho", () => expect(audioVerdict({ peakDb: -40, rmsDb: -55, noiseDb: -70, clips: 0 }, 5)).toBe("quiet"));
  it("głośne tło", () => expect(audioVerdict({ peakDb: -6, rmsDb: -20, noiseDb: -40, clips: 0 }, 5)).toBe("noisy"));
  it("prawidłowo", () => expect(audioVerdict({ peakDb: -6, rmsDb: -20, noiseDb: -60, clips: 0 }, 5)).toBe("ok"));
});
