import * as React from "react"
import { createPortal } from "react-dom"

import { Button } from "@/components/ui/button"
import { PartBoundary } from "@/lazy-page"

/** The parts that Dialog and Sheet share: who opens and closes the window, and its name. */
type Overlay = { open: boolean; setOpen: (open: boolean) => void; name: string; setName: (name: string) => void; describedBy?: string; setDescribed: (described: boolean) => void }
const OverlayContext = React.createContext<Overlay | null>(null)

export function useOverlay() {
  const overlay = React.useContext(OverlayContext)
  if (!overlay) throw new Error("Put this inside a Dialog or a Sheet")
  return overlay
}

export type OverlayProps = { open?: boolean; onOpenChange?: (open: boolean) => void; children?: React.ReactNode }

export function OverlayRoot({ open, onOpenChange, children }: OverlayProps) {
  const [own, setOwn] = React.useState(false)
  const [name, setName] = React.useState("")
  const [described, setDescribed] = React.useState(false)
  const description = React.useId()
  const setOpen = (next: boolean) => { setOwn(next); onOpenChange?.(next) }
  return <OverlayContext value={{ open: open ?? own, setOpen, name, setName, describedBy: described ? description : undefined, setDescribed }}>{children}</OverlayContext>
}

/** True while the window is open and for the moment it takes to slide away; Astryx itself keeps closed content in the page. */
export function useMounted(open: boolean) {
  const [mounted, setMounted] = React.useState(open)
  React.useEffect(() => {
    if (open) return setMounted(true)
    const gone = setTimeout(() => setMounted(false), 600)
    return () => clearTimeout(gone)
  }, [open])
  return open || mounted
}

// These three carry Astryx's motion and gesture code, so a page loads them when a window first opens.
export const Drawer = React.lazy(() => import("@astryxdesign/core/Drawer").then((all) => ({ default: all.Drawer })))
export const BottomSheet = React.lazy(() => import("@astryxdesign/core/BottomSheet").then((all) => ({ default: all.BottomSheet })))
export const AstryxDialog = React.lazy(() => import("@astryxdesign/core/Dialog").then((all) => ({ default: all.Dialog })))

/** The browser already blocks the page behind a modal window; this also hides it from tools that read the page's roles. */
function PageHidden({ when }: { when: boolean }) {
  React.useEffect(() => {
    if (!when) return
    const page = document.getElementById("root")
    page?.setAttribute("aria-hidden", "true")
    return () => page?.removeAttribute("aria-hidden")
  }, [when])
  return null
}

/** Draws a window in the body, so that the styles of the place that opens it do not reach it. If its code cannot load, that place says so. */
export const inBody = (overlay: React.ReactNode, open: boolean) => <PartBoundary message={document.documentElement.lang === "en"
  ? "This window could not open. Copy what you typed, then reload the page." : "Không mở được cửa sổ này. Hãy chép lại phần đã nhập rồi tải lại trang."}>
  {createPortal(<React.Suspense>{overlay}<PageHidden when={open} /></React.Suspense>, document.body)}
</PartBoundary>

type PartProps = Omit<React.ComponentProps<"button">, "ref"> & { render?: React.ReactElement }

function OverlayButton({ opens, render = <Button variant="outline" />, onClick, children, ...props }: PartProps & { opens: boolean }) {
  const { open, setOpen } = useOverlay()
  return React.cloneElement(render, {
    ...props,
    ...(opens ? { "aria-haspopup": "dialog", "aria-expanded": open } : null),
    onClick: (event: React.MouseEvent<HTMLButtonElement>) => { onClick?.(event); if (!event.defaultPrevented) setOpen(opens) },
  } as object, children)
}

export const OverlayTrigger = (props: PartProps) => <OverlayButton opens {...props} />
export const OverlayClose = (props: PartProps) => <OverlayButton opens={false} {...props} />

export function OverlayTitle(props: React.ComponentProps<"h2">) {
  const { setName } = useOverlay()
  // Astryx's Drawer and BottomSheet take their name as text.
  return <h2 {...props} ref={(title) => { if (title) setName(title.textContent ?? "") }} />
}

/** The window's description; the window points to it with aria-describedby only while it is there. */
export function OverlayDescription(props: React.ComponentProps<"p">) {
  const { describedBy, setDescribed } = useOverlay()
  React.useEffect(() => { setDescribed(true); return () => setDescribed(false) }, [setDescribed])
  return <p {...props} id={describedBy} />
}
