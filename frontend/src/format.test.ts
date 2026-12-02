import { describe, expect, it } from "vitest";

import { date, fileSize, label, money } from "./format";

describe("format", () => {
  it("formats rupees with Indian digit grouping", () => {
    expect(money("21386.13")).toBe("₹21,386.13");
    expect(money("1000000")).toBe("₹10,00,000.00");
    expect(money(null)).toBe("");
  });

  it("formats calendar dates without a timezone shift", () => {
    expect(date("2026-12-01")).toBe("1 Dec 2026");
    expect(date(null)).toBe("");
  });

  it("humanises codes", () => {
    expect(label("OWN_DAMAGE")).toBe("Own damage");
    expect(label("IN_REVIEW")).toBe("In review");
    expect(label("FIR")).toBe("FIR");
    expect(label("RC_COPY")).toBe("RC copy");
    expect(label("MISSING_FIR")).toBe("Missing FIR");
  });

  it("formats file sizes", () => {
    expect(fileSize(512)).toBe("512 B");
    expect(fileSize(2048)).toBe("2 KB");
    expect(fileSize(3 * 1024 * 1024)).toBe("3.0 MB");
  });
});
