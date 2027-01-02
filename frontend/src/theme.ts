import { defineTheme } from "@astryxdesign/core/theme";

const idle = ':is([aria-disabled="true"]):not([aria-busy="true"])';
const pressed = ':is([aria-pressed="true"], [role="tab"][aria-selected="true"])';
const disabled = { opacity: "1", color: "var(--muted)", backgroundColor: "var(--panel)", borderColor: "var(--border)" };
const chosen = { color: "var(--on-chosen)", backgroundColor: "var(--chosen)", borderColor: "var(--chosen)" };
const plain = {
  color: "var(--text)",
  backgroundColor: "var(--panel)",
  borderColor: "var(--border)",
  ":hover": { boxShadow: "inset 0 0 0 1px currentColor" },
  [pressed]: chosen,
  [idle]: disabled,
};
const field = {
  height: "auto",
  minHeight: "var(--control-height)",
  padding: ".45rem 1rem",
  fontSize: "inherit",
  lineHeight: "inherit",
  color: "var(--text)",
  backgroundColor: "var(--panel)",
  borderWidth: "1.5px",
  borderStyle: "solid",
  borderColor: "var(--border)",
  boxShadow: "none",
  ":focus-visible": { borderColor: "var(--text)", outline: "2px solid var(--text)", outlineOffset: "1px" },
  ':is([aria-invalid="true"])': { borderColor: "var(--destructive)" },
};

/**
 * The look "Trên vành bánh xe" as an Astryx theme: colours, fonts, shapes and sizes, [light, dark].
 * tokens.css gives these values their Tori names (--text, --panel, ...) and holds what only Tori has: the wheel, the sky, the bench.
 * vite.config.ts turns this file into CSS, so the page has its colours before React starts.
 */
export const theme = {
  ...defineTheme({
    name: "tori",
    tokens: {
      "--color-background-body": ["#f6f8f9", "#171c20"],
      "--color-background-surface": ["#ffffff", "#222a30"],
      "--color-background-card": ["#ffffff", "#222a30"],
      "--color-background-popover": ["#ffffff", "#222a30"],
      "--color-text-primary": ["#20282d", "#f5f8f9"],
      "--color-text-secondary": ["#4e5b63", "#c0ccd2"],
      "--color-text-disabled": ["#4e5b63", "#c0ccd2"],
      "--color-text-accent": ["#50591b", "#d5e67d"],
      "--color-icon-primary": ["#20282d", "#f5f8f9"],
      "--color-icon-secondary": ["#4e5b63", "#c0ccd2"],
      "--color-icon-accent": ["#50591b", "#d5e67d"],
      "--color-accent": ["#50591b", "#d5e67d"],
      "--color-on-accent": ["#ffffff", "#252c0b"],
      "--color-border": ["#cbd4d8", "#4a5c66"],
      "--color-border-emphasized": ["#65737a", "#9bafb9"],
      "--color-border-control": ["#65737a", "#9bafb9"],
      "--color-error": ["#b3261e", "#ffb4ab"],
      "--color-on-error": ["#ffffff", "#20282d"],
      "--color-text-error": ["#b3261e", "#ffb4ab"],
      "--color-error-muted": ["#fbeae8", "#4a2326"],
      "--color-on-error-muted": ["#b3261e", "#ffb4ab"],
      "--focus-outline-color": "currentColor",
      "--font-family-body": '"Be Vietnam Pro", system-ui, sans-serif',
      "--font-family-heading": '"Manrope Variable", Arial, sans-serif',
      // Nothing on the page is smaller than 14 px.
      "--font-size-2xs": ".875rem",
      "--font-size-xs": ".875rem",
      "--font-size-sm": ".875rem",
      "--font-size-base": "1rem",
      "--font-size-lg": "1.2rem",
      "--text-body-leading": "1.5",
      "--text-label-leading": "1.55",
      "--radius-inner": ".6rem",
      "--radius-element": "999px",
      "--radius-container": "1.75rem",
      "--radius-full": "999px",
      // The shared control height follows the shop breakpoint.
      "--size-element-sm": "var(--control-height)",
      "--size-element-md": "var(--control-height)",
      "--size-element-lg": "var(--control-height)",
    },
    components: {
      button: {
        base: {
          height: "auto",
          minHeight: "var(--control-height)",
          padding: ".5rem 1.1rem",
          fontSize: "inherit",
          lineHeight: "inherit",
          fontWeight: "600",
          whiteSpace: "inherit",
          borderWidth: "1.5px",
          borderStyle: "solid",
        },
        "variant:default": {
          minHeight: "var(--control-height)",
          padding: ".45rem 1.25rem",
          color: "var(--primary-foreground)",
          backgroundColor: "var(--primary)",
          borderColor: "var(--primary)",
          ":hover": { boxShadow: "inset 0 0 0 1px currentColor" },
          [pressed]: chosen,
          [idle]: disabled,
        },
        "variant:outline": plain,
        "variant:link": { ...plain, backgroundColor: "transparent", borderColor: "transparent", paddingInline: "0", ":hover": { textDecoration: "underline" } },
        "variant:ghost": { ...plain, backgroundColor: "transparent", borderColor: "transparent", ":hover": { backgroundColor: "var(--stage)" } },
        "variant:destructive": { ...plain, color: "var(--color-on-error)", backgroundColor: "var(--destructive)", borderColor: "var(--destructive)" },
      },
      "text-input": { base: field },
      selector: { base: field },
      "text-area": { base: { ...field, borderRadius: "calc(var(--radius) * .7)" } },
    },
  }),
  __built: true as const,
};
