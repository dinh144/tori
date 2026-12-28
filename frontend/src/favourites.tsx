import { Heart } from "lucide-react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { favouriteStore } from "./favourite-toggle";
import { request, RequestError } from "./staff-request";
import "./favourites.css";

export const favouritePath = (slug: string) => `/me/favourites/${encodeURIComponent(slug)}`;

// Null for a guest; no customer for staff, who get no hearts.
export type Saved = { customer: boolean; slugs: string[] } | null;

const listeners = new Set<() => void>();
let version = 0;
const changed = () => { version += 1; listeners.forEach((listener) => listener()); };
const store = favouriteStore((slug, on) => request(favouritePath(slug), { method: on ? "PUT" : "DELETE" }), changed);
let saved: Saved | undefined;
let loadedFor = "";

// Once for all hearts of a page, and again after each navigation, also back to the same page:
// somebody may have signed in or out in between.
function load(visit: string, initial?: NonNullable<Saved>) {
  if (visit === loadedFor) return;
  loadedFor = visit;
  const slugs = store.loading();
  if (initial) {
    saved = initial;
    slugs(initial.slugs);
    return;
  }
  request<Saved>("/me/favourites/slugs").then((answer) => {
    if (visit !== loadedFor) return;
    saved = answer;
    slugs(answer?.slugs ?? []);
    changed();
  }, () => { if (visit === loadedFor) loadedFor = ""; });
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
};

export function HeartButton({ slug, name, locale, initial }: { slug: string; name: string; locale: Locale; initial?: NonNullable<Saved> }) {
  const vi = locale === "vi";
  const { key, pathname, search } = useLocation();
  const navigate = useNavigate();
  useSyncExternalStore(subscribe, () => version);
  useEffect(() => load(key, initial), [key, initial]);
  const [error, setError] = useState("");
  const toSignIn = useCallback(() => void navigate("/account/login", { state: { next: pathname + search } }), [navigate, pathname, search]);
  const button = useRef<HTMLButtonElement>(null);
  if (saved === undefined || saved?.customer === false) return null;

  function press() {
    setError("");
    if (!saved) return toSignIn();
    store.press(slug).catch((failure: unknown) => {
      if (failure instanceof RequestError && failure.status === 401) return toSignIn();
      setError(failure instanceof RequestError && failure.code === "favourite_limit"
        ? vi ? "Bạn đã lưu đủ 100 sản phẩm. Hãy bỏ bớt trước." : "You already saved 100 products. Remove some first."
        : vi ? "Chưa lưu được. Hãy thử lại." : "Could not save. Try again.");
    });
  }

  return <span className="heart">
    <Button ref={button} variant="outline" size="icon" aria-pressed={!!saved && store.isOn(slug)} aria-label={vi ? `Yêu thích: ${name}` : `Favourite: ${name}`} onClick={press}>
      <Heart aria-hidden="true" />
    </Button>
    {error && <small role="alert">{error}</small>}
  </span>;
}
