import { describe, expect, it } from "vitest";
import { en } from "./i18n/en";
import { pl } from "./i18n/pl";
import { translate } from "./prefs";

describe("i18n", () => {
  it("EN ma dokładnie te same klucze co PL", () => {
    expect(Object.keys(en).sort()).toEqual(Object.keys(pl).sort());
  });
  it("żadne tłumaczenie nie jest puste, a parametry {x} się zgadzają", () => {
    for (const k of Object.keys(pl) as (keyof typeof pl)[]) {
      expect(pl[k].trim(), k).not.toBe("");
      expect(en[k].trim(), k).not.toBe("");
      const p = (s: string) => (s.match(/\{\w+\}/g) ?? []).sort();
      expect(p(en[k]), k).toEqual(p(pl[k]));
    }
  });
  it("translate podstawia parametry", () => {
    expect(translate("pl", "status.found", { n: 3 })).toBe("3 wykrytych zjawisk");
    expect(translate("en", "common.minutes", { n: 5 })).toBe("5 min");
  });
});
