import * as React from "react"
import { Button as AstryxButton } from "@astryxdesign/core/Button"
import { useMergedRefs } from "@astryxdesign/core/hooks"
import { Link, type LinkProps } from "react-router"

type ButtonProps = Omit<React.ComponentProps<"button">, "type"> & {
  type?: "button" | "submit" | "reset"
  /** `default` is the main action. Use outline for secondary actions and ghost or link for utilities. */
  variant?: "default" | "outline" | "secondary" | "ghost" | "link" | "destructive"
  size?: "default" | "xs" | "sm" | "lg" | "icon" | "icon-xs" | "icon-sm" | "icon-lg"
  /** A router link, or another element, to draw as this button. */
  render?: React.ReactElement
  /** Shows a spinner and blocks a second press; the button keeps its place and focus. Pass false, not undefined, while idle. */
  loading?: boolean
  /** Why the button is disabled, shown on hover and keyboard focus. */
  disabledReason?: string
}

const sizes = { default: "md", xs: "sm", sm: "sm", lg: "lg", icon: "md", "icon-xs": "sm", "icon-sm": "sm", "icon-lg": "lg" } as const

/** The text of plain children; an empty string leaves the name to the content itself. */
function plainText(children: React.ReactNode): string {
  const parts = React.Children.toArray(children)
  return parts.every((part) => typeof part === "string" || typeof part === "number") ? parts.join("") : ""
}

const RouterLink = ({ href, ...props }: Omit<LinkProps, "to"> & { href?: string }) => <Link to={href ?? ""} {...props} />

/** Astryx gives every button an empty live region for its loading message. One that never loads does not need it. */
function dropLiveRegion(button: HTMLButtonElement | null) {
  const region = button?.querySelector(':scope > [role="status"]')
  region?.removeAttribute("role")
  region?.removeAttribute("aria-live")
}

function Button({ variant = "default", size = "default", render, loading, disabled, disabledReason, children, ref, ...props }: ButtonProps) {
  const merged = useMergedRefs(ref, loading === undefined ? dropLiveRegion : undefined)
  if (render && render.type !== Link) return React.cloneElement(render, { ...props, ref, disabled, children } as object)
  const link = render && { ...(render.props as object), href: String((render.props as LinkProps).to), as: RouterLink, to: undefined }
  return (
    <AstryxButton
      data-slot="button"
      // The theme chooses the look by this name.
      data-variant={variant === "secondary" ? "outline" : variant}
      {...props}
      {...link}
      ref={merged}
      label={props["aria-label"] ?? plainText(children)}
      variant={variant === "default" ? "primary" : "secondary"}
      size={sizes[size]}
      isDisabled={disabled}
      isLoading={loading}
      tooltip={disabled ? disabledReason : undefined}
    >
      {children}
    </AstryxButton>
  )
}

/** For an element that only has to look like a button. */
const buttonVariants = (_?: Pick<ButtonProps, "variant" | "size">) => "button"

export { Button, buttonVariants }
