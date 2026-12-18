/** Treat external labels as literal text. Keep signed numeric measures numeric. */
export function csvCell(value: unknown): string {
  let text = String(value ?? "");
  if (typeof value === "string" && (/^[\t\r\n]/.test(text) || /^\s*[=+@-]/.test(text))) {
    text = "'" + text;
  }
  return '"' + text.replaceAll('"', '""') + '"';
}

export function downloadCsv(name: string, header: string[], rows: unknown[][]) {
  const lines = [header, ...rows].map((row) => row.map(csvCell).join(","));
  const url = URL.createObjectURL(
    new Blob(["\ufeff" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = name + ".csv";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
