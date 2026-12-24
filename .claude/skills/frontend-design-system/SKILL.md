---
name: frontend-design-system
description: Build consistent, accessible, responsive UI — design tokens (colors, spacing, typography, radii, shadows), component library structure, Tailwind/shadcn patterns, forms, tables, modals, loading/empty/error states, dark mode, responsive layouts, and WCAG 2.2 AA accessibility. Use this skill whenever the user asks to build or restyle pages, components, dashboards, admin panels, landing pages, or forms in React/Next.js (or similar), or asks to make UI consistent, accessible, responsive, or "look better".
---

# Frontend Design System

## First, find the system

Look for an existing design system before writing UI: `tailwind.config.*`, CSS variables in `globals.css`, `components/ui/`, theme files, Storybook. **Reuse existing components and tokens**; never hardcode one-off colors or spacing when a token exists.

## Tokens (defaults when none exist)

Tailwind v4 is CSS-first: define tokens with `@theme` in your global CSS (no JS config needed). Use **OKLCH** colours (shadcn/ui's default since its Tailwind v4 update) — perceptually even, so tints and dark-mode variants stay consistent.

```css
@import "tailwindcss";
@theme {
  --color-background: oklch(0.99 0.004 95);
  --color-foreground: oklch(0.22 0.02 260);
  --color-primary: oklch(0.55 0.17 255);
  --font-sans: "Inter Variable", system-ui, sans-serif;
  --radius-md: 0.5rem;
}
.dark { --color-background: oklch(0.17 0.01 260); --color-foreground: oklch(0.96 0.005 95); }
```

Roles to define:
- **Colour roles**, not raw colours (and tint neutrals slightly toward the brand hue instead of pure grey/black): `--background`, `--foreground`, `--primary`, `--primary-foreground`, `--secondary`, `--muted`, `--accent`, `--destructive`, `--success`, `--warning`, `--border`, `--ring`. Light and dark values for each.
- **Spacing**: 4px base scale (4, 8, 12, 16, 24, 32, 48, 64).
- **Typography**: 1–2 font families; scale e.g. 12/14/16/18/20/24/30/36; body 16px; line-height 1.5 body, 1.2 headings.
- **Radius**: sm 4px, md 8px, lg 12px, full.
- **Shadows**: 2–3 elevation levels max.
- **Breakpoints**: Tailwind defaults (sm 640, md 768, lg 1024, xl 1280).

## Visual quality

For making UI look designed rather than AI-generated, also apply the `anti-slop-ui` skill; for marketing/landing sites use `premium-web-design`; for motion use `web-animation`; for the underlying principles see `design-rules`.

## Component structure

```
components/
  ui/          # primitives: button, input, select, checkbox, dialog, dropdown, toast, badge, card, table, skeleton, tabs
  layout/      # app shell, sidebar, header, page header, container
  <feature>/   # composed feature components
```
- Primitives accept `className` and variants (`cva` for variants, `cn()` to merge classes).
- shadcn/ui + Radix is a solid default for accessible primitives in React/Next.js.

## Every data view needs 4 states

1. **Loading** — skeletons matching final layout (not just a spinner)
2. **Empty** — explanation + primary action ("No invoices yet — Create invoice")
3. **Error** — human message + retry; no raw error dumps
4. **Success** — the data

## Forms

- Label every field (visible label, not just placeholder); mark required fields.
- Inline validation on blur/submit; error text below field linked with `aria-describedby`.
- Disable submit + show progress while pending; prevent double submission.
- Preserve user input on error.
- Destructive actions need confirmation dialogs naming the object ("Delete invoice INV-0042?").

## Tables & lists

- Pagination or infinite scroll; sortable headers with `aria-sort`; sticky header for long tables.
- Horizontal scroll container on mobile, or switch to card layout under `md`.
- Row actions in a menu; bulk actions when selection exists.

## Responsive

- Mobile-first classes; test at 360px, 768px, 1280px.
- Touch targets ≥ 44×44px; no hover-only interactions.
- Sidebars collapse to drawer on mobile.

## Accessibility (WCAG 2.2 AA)

- Semantic HTML (`button` for actions, `a` for navigation, headings in order, landmarks).
- Contrast ≥ 4.5:1 text, 3:1 large text and UI components.
- Full keyboard support; visible focus ring (`focus-visible`); focus trapped in modals and returned on close.
- `alt` text for meaningful images, `alt=""` for decorative.
- Don't convey meaning by color alone (add icon/text).
- Respect `prefers-reduced-motion`.
- WCAG 2.2 additions: targets ≥ 24×24 CSS px (2.5.8), focused element never hidden behind sticky headers (2.4.11), a non-drag alternative for drag actions (2.5.7), no cognitive puzzles for login — allow paste and password managers (3.3.8), don't make users re-enter info already given (3.3.7).
- Announce async results (toasts with `role="status"`/`aria-live`).

## Visual quality checklist

- [ ] Consistent spacing rhythm and alignment
- [ ] Clear visual hierarchy (one primary action per view)
- [ ] Tokens only, no stray hex values
- [ ] Dark mode works if supported
- [ ] Loading/empty/error states present
- [ ] Keyboard + screen reader friendly
- [ ] Looks right at mobile, tablet, desktop
