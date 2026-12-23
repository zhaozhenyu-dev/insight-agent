export interface ChartConfig {
  data: Array<Record<string, string | number>>;
  xKey: string;
  series: string[];
}

function numericValue(value: unknown): number | null {
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (typeof value !== "string" || value.trim() === "") {
    return null;
  }
  const normalized = value.replaceAll(",", "");
  const parsed = Number(normalized);
  return Number.isFinite(parsed) ? parsed : null;
}

export function buildChartConfig(
  rows: Record<string, unknown>[],
  columns: string[],
): ChartConfig | null {
  if (rows.length === 0) {
    return null;
  }
  const keys =
    columns.length > 0 ? columns : Object.keys(rows[0] ?? {});
  if (keys.length === 0) {
    return null;
  }

  const numericColumns = keys.filter((key) => {
    const values = rows
      .map((row) => row[key])
      .filter((value) => value !== null && value !== undefined);
    return (
      values.length > 0 &&
      values.every((value) => numericValue(value) !== null)
    );
  });
  if (numericColumns.length === 0) {
    return null;
  }

  const labelColumn = keys.find(
    (key) => !numericColumns.includes(key),
  );
  const xKey = labelColumn ?? "label";
  const data = rows.map((row, index) => {
    const item: Record<string, string | number> = {
      [xKey]:
        labelColumn !== undefined
          ? String(row[labelColumn] ?? "未分类")
          : rows.length === 1
            ? "查询结果"
            : `第 ${index + 1} 项`,
    };
    for (const column of numericColumns) {
      item[column] = numericValue(row[column]) ?? 0;
    }
    return item;
  });

  return {
    data,
    xKey,
    series: numericColumns,
  };
}
