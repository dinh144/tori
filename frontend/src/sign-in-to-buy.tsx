import { useEffect, useState } from "react";
import { Link } from "react-router";
import { shopRequest } from "./api";
import type { Locale } from "./api";
import type { CashMethod } from "./cash-choice";

// Not in cash-choice.tsx: the cart is on every page, and the reasons there would come with it.
export interface PaymentMethods { card: boolean; cash_methods: CashMethod[]; cash_sign_in_required: boolean; bank_transfer: boolean }

/** The way to sign in that comes back to the checkout. */
export const SignIn = ({ locale }: { locale: Locale }) => <Link to="/account/login" state={{ next: "/checkout" }}>{locale === "vi" ? "Đăng nhập" : "Sign in"}</Link>;

export const cashNeedsSignIn = (shop: PaymentMethods) => shop.card === false && !shop.bank_transfer && shop.cash_methods.length > 0 && shop.cash_sign_in_required;

export function usePaymentMethods() {
  const [shop, setShop] = useState<PaymentMethods | "failed">();
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    void shopRequest<PaymentMethods>("/checkout/payment-methods").then((methods) => {
      if (active) setShop(methods);
    }, () => { if (active) setShop("failed"); });
    return () => { active = false; };
  }, [attempt]);
  return { shop, retry: () => { setShop(undefined); setAttempt((value) => value + 1); } };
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
