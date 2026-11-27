import { describe, expect, it } from "vitest";
import { formatMoney } from "./currency";

describe("currency formatting safety", () => {
  it("uses Indian numbering grouping for INR", () => {
    expect(formatMoney(150000, "INR")).toBe("₹1,50,000");
  });

  it("never silently substitutes INR or USD when currency code is missing or invalid", () => {
    const missing = formatMoney(1200, null);
    expect(missing).not.toContain("₹");
    expect(missing).not.toContain("$");
    expect(missing.toLowerCase()).toContain("currency unavailable");

    const invalid = formatMoney(500, "currency unavailable");
    expect(invalid).not.toContain("₹");
    expect(invalid).not.toContain("$");
    expect(invalid.toLowerCase()).toContain("currency unavailable");
  });
});
