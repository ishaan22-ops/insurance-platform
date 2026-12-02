const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 2 });
const dateFmt = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const dateTimeFmt = new Intl.DateTimeFormat("en-IN", {
  day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
});

/** "21386.13" -> "₹21,386.13" (Indian digit grouping). Empty for null. */
export function money(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === "") return "";
  return inr.format(Number(value));
}

/** "2026-12-01" (calendar date, no timezone shift) or ISO datetime -> "1 Dec 2026". */
export function date(value: string | null | undefined): string {
  if (!value) return "";
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    const [y, m, d] = value.split("-").map(Number);
    return dateFmt.format(new Date(y, m - 1, d));
  }
  return dateFmt.format(new Date(value));
}

export function dateTime(value: string | null | undefined): string {
  return value ? dateTimeFmt.format(new Date(value)) : "";
}

const ACRONYMS: Record<string, string> = { fir: "FIR", rc: "RC", idv: "IDV", gst: "GST", ncb: "NCB" };

/** "OWN_DAMAGE" -> "Own damage"; keeps acronyms ("RC_COPY" -> "RC copy", "FIR" -> "FIR"). */
export function label(code: string | null | undefined): string {
  if (!code) return "";
  const words = code.toLowerCase().split("_").map((w) => ACRONYMS[w] ?? w);
  const text = words.join(" ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Today's calendar date in the user's timezone as YYYY-MM-DD. */
export function today(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}
