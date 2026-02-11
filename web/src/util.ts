export function fmtIso(iso: string | null | undefined): string {
  if (!iso) return "-";
  // DB stores Z timestamps already; keep it readable.
  return iso.replace("T", " ").replace("Z", " UTC");
}

export function clamp(n: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, n));
}

export function sparklinePath(values: number[], w: number, h: number): string {
  if (values.length < 2) return "";
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const dx = w / (values.length - 1);
  return values
    .map((v, i) => {
      const x = i * dx;
      const y = h - ((v - min) / span) * h;
      return `${i === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
    })
    .join(" ");
}

