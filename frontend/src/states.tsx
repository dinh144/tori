import { createContext, useContext, useEffect, useId, useState } from "react";
import type { ComponentProps, ReactNode, Ref } from "react";
import type { Locale } from "./api";
import { Button } from "./components/ui/button";
import { Empty, EmptyDescription } from "./components/ui/empty";
import { Skeleton } from "./components/ui/skeleton";
import { Spinner } from "./components/ui/spinner";
import "./states.css";

/** The waiting states of the whole shop. Another component kit replaces them here. */

/** Bars in place of lines of text; each width is a share of the line. */
export function Bars({ widths }: { widths: number[] }) {
  return widths.map((width, index) => <Skeleton key={index} className="bar" style={{ width: `${width}%` }} />);
}

/** The rows of a list that loads. The page says so itself. */
export function Rows({ count }: { count: number }) {
  return <div className="loading-rows" aria-hidden="true">{Array.from({ length: count }, (_, index) => <Skeleton key={index} className="loading-row" />)}</div>;
}

/** Says once that something loads, and shows grey shapes in the size of what is coming: `children`, or `rows` of a list. */
export function Loading({ locale, rows = 4, children }: { locale: Locale; rows?: number; children?: ReactNode }) {
  return <>
    <p role="status" className="sr-only">{locale === "vi" ? "Đang tải…" : "Loading…"}</p>
    {children ? <div className="loading" aria-hidden="true">{children}</div> : <Rows count={rows} />}
  </>;
}

/** A page whose code is still on its way: a title and some lines. */
export const PageLoading = ({ locale }: { locale: Locale }) => <Loading locale={locale}><Skeleton className="loading-title" /><Rows count={4} /></Loading>;

/** The cards of a product list. The list says itself that it loads. */
export function CardShapes({ count }: { count: number }) {
  return <ul className="shop-list" aria-hidden="true">{Array.from({ length: count }, (_, index) => <li key={index}>
    <div className="shop-tile"><Skeleton className="shop-photo" /><Bars widths={[40, 90, 60, 50, 45]} /></div>
  </li>)}</ul>;
}

/** The product page: the sky, the photo's place and the wheel below it. */
export function ProductShape({ locale }: { locale: Locale }) {
  return <div className="product"><Loading locale={locale}>
    <div className="product-top product-shape">
      <div className="product-head"><Bars widths={[45, 100, 70, 60]} /></div>
      <div className="product-photo"><Skeleton /></div>
      <div className="product-shape-wheel" />
    </div>
  </Loading></div>;
}

export function JournalShapes() {
  return <div className="journal-list">{[1, 2, 3, 4].map((item) => <div key={item}><span className="journal-photo" /><Bars widths={[80, 95, 60]} /></div>)}</div>;
}

export function ArticleShape() {
  return <div className="journal-article"><Skeleton className="loading-title" /><Bars widths={[90, 70]} /><span className="journal-photo" /><Bars widths={[98, 95, 97, 60]} /></div>;
}

// Several buttons often share one busy flag; only the pressed one shows the spinner.
let pressed = "";

/** The error stands below the button, which can be the last thing on the screen. */
export const show = (node: HTMLElement | null) => node?.scrollIntoView({ block: "nearest" });

/** A button that starts a request: locked while `busy`, with a spinner on the one that was pressed.
 * That one also carries the `error`. Give `place` where a new answer replaces the form around the button. */
export function WaitButton({ busy, error, place, disabled, onClick, children, ...props }: ComponentProps<typeof Button> & { busy: boolean; error?: string; place?: string }) {
  const own = useId();
  const id = place ?? own;
  // Whether this was the pressed button is fixed when its own `busy` starts, so a press elsewhere or a form the browser refuses moves nothing.
  const [started, setStarted] = useState(busy);
  const [mine, setMine] = useState(() => pressed === id);
  if (started !== busy) {
    setStarted(busy);
    if (busy) setMine(pressed === id);
  }
  const waiting = busy && mine;
  return <>
    <Button {...props} disabled={busy || disabled} aria-busy={waiting || undefined} onClick={(event) => { pressed = id; onClick?.(event); }}>
      {children}{waiting && <Spinner role={undefined} aria-label={undefined} aria-hidden="true" />}
    </Button>
    {error && !busy && mine && <p role="alert" ref={show}>{error}</p>}
  </>;
}

/** An empty list: what is not there, and what to do next (a sentence, a link or a button). */
export function Nothing({ children, next }: { children: ReactNode; next?: ReactNode }) {
  return <Empty className="nothing"><EmptyDescription><p>{children}</p>{typeof next === "string" && <p>{next}</p>}</EmptyDescription>{typeof next !== "string" && next}</Empty>;
}

export function PageHeader({ title, description, action, headingRef }: {
  title: string; description?: string; action?: ReactNode; headingRef?: Ref<HTMLHeadingElement>;
}) {
  return <div className="page-header">
    <div><h1 ref={headingRef} tabIndex={headingRef ? -1 : undefined}>{title}</h1>{description && <p>{description}</p>}</div>
    {action}
  </div>;
}

export function ErrorState({ title, detail, action }: { title: string; detail?: string; action: ReactNode }) {
  return <div className="error-state">
    <div role="alert"><p><strong>{title}</strong></p>{detail && <p>{detail}</p>}</div>
    {action}
  </div>;
}

/** Where an open staff page tells the menu how much work waits. The shop has no such menu. */
export const NavCount = createContext<(path: string, value?: number) => void>(() => {});

/** Puts a number the page has already loaded beside its name in the menu, until the page closes: nobody updates it after that. */
export function useNavCount(path: string, value?: number) {
  const count = useContext(NavCount);
  useEffect(() => { count(path, value); return () => count(path); }, [count, path, value]);
}
