import { describe, expect, it } from "vitest";
import { buildChartConfig } from "./chart";

describe("buildChartConfig", () => {
  it("creates a single aggregate bar with a Decimal string", () => {
    expect(
      buildChartConfig([{ gmv: "125736.00" }], ["gmv"]),
    ).toEqual({
      xKey: "label",
      series: ["gmv"],
      data: [
        {
          label: "查询结果",
          gmv: 125736,
        },
      ],
    });
  });

  it("uses a text column as the x axis and keeps numeric series", () => {
    const config = buildChartConfig(
      [
        { month: "2026-01", sales: "100.50", orders: 2 },
        { month: "2026-02", sales: "220.00", orders: 4 },
      ],
      ["month", "sales", "orders"],
    );

    expect(config).toEqual({
      xKey: "month",
      series: ["sales", "orders"],
      data: [
        {
          month: "2026-01",
          sales: 100.5,
          orders: 2,
        },
        {
          month: "2026-02",
          sales: 220,
          orders: 4,
        },
      ],
    });
  });

  it("returns null when no column can be converted to a number", () => {
    expect(
      buildChartConfig(
        [{ name: "甲公司", region: "山东" }],
        ["name", "region"],
      ),
    ).toBeNull();
  });

  it("returns null for an empty result", () => {
    expect(buildChartConfig([], ["gmv"])).toBeNull();
  });
});
