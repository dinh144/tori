import { useState } from "react";
import type { Locale } from "./api";
import { useCart } from "./cart";
import { Input } from "./components/ui/input";
import { request } from "./staff-request";
import { WaitButton } from "./states";
import "./bike-item.css";

export function AddItem({ bike, locale, sku }: { bike: string; locale: Locale; sku?: string }) {
  const { invalidate } = useCart();
  const vi = locale === "vi";
  const [state, setState] = useState<"idle" | "busy" | "error" | "added">("idle");
  return <form className="bike-item" onSubmit={async event => {
    event.preventDefault();
    const item = sku ?? String(new FormData(event.currentTarget).get("sku")).trim();
    setState("busy");
    try {
      const { checkout_id, revision } = await request<{ checkout_id: string; revision: number }>("/cart");
      await request("/me/bikes/" + bike + "/items", {
        method: "POST", body: JSON.stringify({ sku: item, checkout_id, revision, loose: true }),
      });
      invalidate();
      setState("added");
    } catch { setState("error"); }
  }}>
    {!sku && <label>{vi ? "Mã sản phẩm mới" : "New item SKU"}
      <Input name="sku" required maxLength={128} onChange={() => setState("idle")} disabled={state === "busy"} />
    </label>}
    <WaitButton type="submit" busy={state === "busy"} disabled={state === "added"}>{vi ? "Thêm vào giỏ, giao rời" : "Add loose to cart"}</WaitButton>
    {state === "added" && <p role="status" className="notice" data-tone="success">{vi ? "Đã thêm sản phẩm. Không tính lại tiền xe." : "Item added. The bike won’t be charged again."}</p>}
    {state === "error" && <p role="alert">{vi ? "Không thể thêm. Hãy kiểm tra mã, giỏ hàng và trạng thái xe." : "Could not add this item. Check the SKU, cart and bike status."}</p>}
  </form>;
}
