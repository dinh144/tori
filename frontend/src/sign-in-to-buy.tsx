import { useEffect, useState } from "react";
import { Link } from "react-router";
import { shopRequest } from "./api";
import type { Locale } from "./api";
import type { CashMethod } from "./cash-choice";

// Not in cash-choice.tsx: the cart is on every page, and the reasons there would come with it.
export interface PaymentMethods { card: boolean; cash_methods: CashMethod[]; cash_sign_in_required: boolean; bank_transfer: boolean }

/** The way to sign in that comes back to the checkout. */
export const SignIn = ({ locale }: { locale: Locale }) => <Link to="/account/login" state={{ next: "/checkout" }}>{locale === "vi" ? "Đăng nhập" : "Sign in"}</Link>;

/** Said to a guest before anything is typed when nothing can be paid without an account. */
export function SignInToBuy({ locale }: { locale: Locale }) {
  const [needed, setNeeded] = useState(false);
  useEffect(() => {
    let active = true;
    shopRequest<PaymentMethods>("/checkout/payment-methods").then((shop) => {
      if (active) setNeeded(shop.card === false && !shop.bank_transfer && shop.cash_methods.length > 0 && shop.cash_sign_in_required);
    }, () => {});
    return () => { active = false; };
  }, []);
  return needed && <p role="status" className="notice" data-tone="info">{locale === "vi"
    ? "Cửa hàng hiện chưa nhận thẻ. Để mua hàng, hãy đăng nhập rồi trả tiền mặt khi nhận. Giỏ hàng được giữ nguyên."
    : "The shop does not take cards at the moment. To buy, sign in and pay cash when you receive the order. Your cart is kept."} <SignIn locale={locale} /></p>;
}

/** Whether customers can choose bank transfer now; false until the shop answers. */
export function useBankOffered() {
  const [offered, setOffered] = useState(false);
  useEffect(() => {
    let active = true;
    void shopRequest<PaymentMethods>("/checkout/payment-methods").then((shop) => { if (active) setOffered(shop.bank_transfer); }, () => undefined);
    return () => { active = false; };
  }, []);
  return offered;
}
