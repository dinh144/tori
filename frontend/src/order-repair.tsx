import { Link } from "react-router";
import { formatPrice, type Locale } from "./api";

export type RepairFacts = { visit_id: string | null; lines: { kind: "labour" | "part"; description: string; amount_vnd: number; quantity: number }[] };

/** What an order for a finished repair paid for, in place of its goods. */
export function OrderRepair({ locale, repair, visit }: { locale: Locale; repair: RepairFacts; visit: (id: string) => string }) {
  const vi = locale === "vi";
  return <>
    <h2>{vi ? "Sửa xe" : "Repair"}</h2>
    <ul>{repair.lines.map((line, index) => <li key={index}>{line.kind === "labour" ? vi ? "Công sửa" : "Labour" : vi ? "Phụ tùng" : "Part"}: {line.description}{line.quantity > 1 && ` · ×${line.quantity}`} · {formatPrice(line.amount_vnd, locale, "VND")}</li>)}</ul>
    {repair.visit_id && <p><Link to={visit(repair.visit_id)}>{vi ? "Xem lịch sửa xe" : "View the repair visit"}</Link></p>}
  </>;
}
