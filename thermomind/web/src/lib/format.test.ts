import { describe, expect, it } from "vitest";
import { convert, fmtBytes, fmtDuration, fmtValue, tempLevel, unitLabel } from "./format";

describe("format", () => {
  it("konwersja °C → °F tylko dla temperatur", () => {
    expect(convert(100, "°C", "F")).toEqual({ value: 212, unit: "°F" });
    expect(convert(50, "%", "F")).toEqual({ value: 50, unit: "%" });
    expect(unitLabel("°C", "F")).toBe("°F");
  });
  it("brak wartości to kreska, nie zero", () => {
    expect(fmtValue(null, "°C")).toBe("—");
    expect(fmtValue(undefined, "W")).toBe("—");
  });
  it("precyzja zależna od jednostki", () => {
    expect(fmtValue(1.23456, "V", "C", "en-GB")).toBe("1.235");
    expect(fmtValue(4321.6, "MHz", "C", "en-GB")).toBe("4,322");
  });
  it("czas trwania i rozmiary", () => {
    expect(fmtDuration(90061)).toBe("1 d 1 h 1 min");
    expect(fmtDuration(59)).toBe("59 s");
    expect(fmtBytes(1536)).toBe("1.5 KB");
  });
  it("poziom temperatury względem progów", () => {
    expect(tempLevel(null, 80, 90)).toBe("none");
    expect(tempLevel(85, 80, 90)).toBe("warn");
    expect(tempLevel(90, 80, 90)).toBe("crit");
  });
});
