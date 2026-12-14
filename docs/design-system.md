# Design system

The design system of the workspace (FR-060 to FR-063): the tokens, two global utility
classes and thirteen components in `frontend/src/design/`. A later feature builds its screens
from these and adds nothing of its own: no colour, size, spacing or font literal anywhere
outside `tokens.css` (`frontend/tests/no-fixed-values.test.ts` enforces it).

See it: `npm run dev` in `frontend/` and open `/gallery.html`, or build and open the same
page. The gallery (`frontend/src/gallery.tsx`, `frontend/src/design/gallery/`) shows every
token and every component in every state, with a theme switch.

## How to use it

- Import `design/tokens.css` and `design/base.css` once per page, and set `data-theme="dark"`
  or `"light"` on `<html>`. Nothing else depends on the theme.
- Import a component by its file: `import { Button } from "../design/components/Button/Button"`.
  There are no index files and no default exports. Each exports `<Name>` and `<Name>Props`.
- Style your own layout with CSS modules that use `var(--…)` tokens only. Allowed raw
  values: `0`, `1`, `100%`, `fr`, `transparent`, `currentColor`, `inherit`, unitless numbers.
- `design/` imports nothing from the application (`frontend/tests/layering.test.ts`).

## Rules every component follows

- **Native elements.** Each is built on the native element, so the keyboard behaviour is the
  browser's own unless stated below.
- **Focus.** `base.css` draws the ring on `:focus-visible` for every element
  (`--focus-ring-*`). A component changes it only where the ring would be clipped or would be
  too small to find (AccordionStep draws it inside the header; RadioGroup draws it around
  the row).
- **Never colour alone.** Every state also has a shape, a mark or words.
- **Unavailable, with a reason.** An unavailable control stays in the tab order and is
  announced as disabled (`aria-disabled="true"`); activation is ignored. It takes a dashed
  edge in `--color-border-control`, no fill and `--color-text-faint` text. The reason is
  visible text in the shared style (class `unavailable-reason`: `--color-text-muted`,
  `--font-size-sm`) tied to the control with `aria-describedby`. One deliberate exception:
  a RadioGroup group that cannot be selected states its reason in the group's legend, in
  the legend's style, and its radios leave the tab order (native `fieldset disabled`).
- **Motion.** Only the `--motion-duration-*` tokens; all are `0ms` under
  `prefers-reduced-motion: reduce`, and every state has a resting shape. A change of theme
  is instant: while `<html>` carries `data-theme-changing`, which the controller sets for
  the length of the change, `base.css` runs no transition, so no frame mixes the two themes.
- **Flags in the markup.** A boolean `data-*` attribute is `"true"` or absent.

## Global classes (`base.css`)

| Class | Use |
|-------|-----|
| `visually-hidden` | Text for assistive technology only: read, never drawn |
| `unavailable-reason` | The words that say why a control is unavailable |

`base.css` also resets margins and lists, sets the body type, sizes `h1` (xl), `h2` (lg) and
`h3`–`h6` (md) in the heading face, gives `dialog` the panel surface and the scrim, and draws
the focus ring.

## Tokens

Defined in `frontend/src/design/tokens.css`, the only file that states values.
`frontend/tests/tokens.test.ts` checks every text-on-background pair listed there at 4.5 to 1
and every control edge at 3 to 1, in both themes, and that both themes define the same names.

### Colour

#### Surfaces

| Token | Use | Dark | Light |
|-------|-----|------|-------|
| `--color-bg` | The page | `#12151a` | `#f3f4f6` |
| `--color-bar` | The top bar | `#171a20` | `#ffffff` |
| `--color-panel` | The side panel, the status area, the dialog | `#1a1e25` | `#ffffff` |
| `--color-raised` | Rows, chips, value lines, pill buttons, hover of outline buttons | `#20252e` | `#eef0f3` |
| `--color-field-bg` | Inside a text field | `#12151a` | `#ffffff` |
| `--color-track` | The unfilled part of a progress bar | `#303744` | `#d3d8df` |

#### Edges

| Token | Use | Dark | Light |
|-------|-----|------|-------|
| `--color-line` | Dividers only | `#2a303a` | `#d9dde3` |
| `--color-edge` | The edge of a surface or of a pill that is not a control: dialog, neutral indicator, neutral badge | `#3a4250` | `#c4cad3` |
| `--color-border-control` | Edges of inputs, outline buttons and unchecked marks (3 to 1 on every surface); the dashed edge of an unavailable control | `#7a8496` | `#737c8b` |

#### Text

| Token | Use | Dark | Light |
|-------|-----|------|-------|
| `--color-text` | Body text | `#e6e8ec` | `#1b1f26` |
| `--color-text-muted` | Secondary text; field labels; the reason a control is unavailable | `#b4bbc8` | `#4a5261` |
| `--color-text-faint` | Hints, step summaries, feed labels; the text of an unavailable control | `#9aa3b2` | `#59616f` |
| `--color-accent-text` | Links, selected marks, the focus ring, the accent badge | `#f0b429` | `#7a5000` |

#### Fills

| Token | Use | Dark | Light |
|-------|-----|------|-------|
| `--color-accent` | Fill of the primary button, the current step number, a checked box or switch, the progress fill | `#f0b429` | `#f0b429` |
| `--color-on-accent` | Text and marks on the accent fill | `#1a1405` | `#1a1405` |
| `--color-accent-hover` | The primary button under the pointer | `#f7c85a` | `#e0a51f` |
| `--color-accent-bg` | The tint behind accent text (accent badge) | `#3a2e0c` | `#fbe9b5` |
| `--color-step-done` | The number of a finished step; the border of an "ok" indicator | `#2f5f4a` | `#2f5f4a` |
| `--color-on-step-done` | Text on the finished step number | `#d8f5e6` | `#d8f5e6` |

#### Status tones

| Token | Use | Dark | Light |
|-------|-----|------|-------|
| `--color-success-text` | Success badge; "ok" indicator | `#8fe0b4` | `#1b6442` |
| `--color-success-bg` | Fill of the success badge | `#1f3a2e` | `#ddf3e7` |
| `--color-info-text` | Info badge; title, icon and edge of an info message | `#9cd4f5` | `#1d5a85` |
| `--color-info-bg` | Fill of the info badge and message | `#243447` | `#dcebf7` |
| `--color-warning-text` | Warning badge; title, icon and edge of a warning message | `#ffd166` | `#6b4e00` |
| `--color-warning-bg` | Fill of the warning badge and message | `#3d3212` | `#fbefc9` |
| `--color-error-text` | Error badge and message; the edge and message of a refused field; a failed feed line | `#ffb4ab` | `#8c1d18` |
| `--color-error-bg` | Fill of the error badge and message | `#4a1f1f` | `#fbe3e1` |

#### Map (the same in both themes)

| Token | Use | Dark | Light |
|-------|-----|------|-------|
| `--color-map-surface` | Behind the map; the legend's sample chip | `#1b1e24` | `#1b1e24` |
| `--color-map-casing` | Beneath every drawn line; the edge of a light marker | `#0b0d10` | `#0b0d10` |
| `--color-map-grid` | Grid lines over the map | `rgb(255 255 255 / 0.22)` | `rgb(255 255 255 / 0.22)` |
| `--color-wall` | Walls | `#4fc3f7` | `#4fc3f7` |
| `--color-portal` | Portals | `#ff8a3d` | `#ff8a3d` |
| `--color-light` | Light sources | `#ffe066` | `#ffe066` |

#### Overlay

| Token | Use | Dark | Light |
|-------|-----|------|-------|
| `--color-scrim` | Behind the drawer and the dialog | `rgb(0 0 0 / 0.6)` | `rgb(0 0 0 / 0.45)` |

#### Type

| Token | Use | Value |
|-------|-----|-------|
| `--font-text` | Body text and controls | `"Inter Variable", system-ui, -apple-system, "Segoe UI", sans-serif` |
| `--font-heading` | Headings, step titles, summary counts | `"Space Grotesk Variable", "Inter Variable", system-ui, sans-serif` |
| `--font-mono` | The feed, code, token values | `ui-monospace, "Cascadia Mono", "SFMono-Regular", Menlo, Consolas, "DejaVu Sans Mono", monospace` |
| `--font-size-xs` | 12 px: indicators, badges, group labels in capitals | `0.75rem` |
| `--font-size-sm` | 13 px: step summaries, legend, feed, hints, reasons | `0.8125rem` |
| `--font-size-base` | 14 px: body, controls | `0.875rem` |
| `--font-size-md` | 15 px: step titles, h3 | `0.9375rem` |
| `--font-size-lg` | 18 px: product name, summary counts, h2 | `1.125rem` |
| `--font-size-xl` | 22 px: dialog and page headings, h1 | `1.375rem` |
| `--font-weight-regular` | Body | `400` |
| `--font-weight-medium` | Labels of controls | `500` |
| `--font-weight-semibold` | Headings, badges, primary and outline buttons | `600` |
| `--font-weight-bold` | Emphasised values | `700` |
| `--line-height-tight` | Headings, labels, single lines | `1.25` |
| `--line-height-base` | Running text | `1.5` |
| `--letter-spacing-caps` | Group labels in capitals | `0.06em` |

#### Spacing

| Token | Use | Value |
|-------|-----|-------|
| `--space-0-5` | Spacing scale | `2px` |
| `--space-1` | Spacing scale | `4px` |
| `--space-2` | Spacing scale | `8px` |
| `--space-3` | Spacing scale | `12px` |
| `--space-3-5` | Spacing scale | `14px` |
| `--space-4` | Spacing scale | `16px` |
| `--space-5` | Spacing scale | `20px` |
| `--space-6` | Spacing scale | `24px` |
| `--space-8` | Spacing scale | `32px` |
| `--space-10` | Spacing scale | `40px` |
| `--space-12` | Spacing scale | `48px` |

#### Radii, edges, control heights and the focus ring

| Token | Use | Value |
|-------|-----|-------|
| `--radius-sm` | Checkbox, legend chip | `4px` |
| `--radius-md` | Controls, rows, messages | `8px` |
| `--radius-lg` | Map, status area, dialog | `10px` |
| `--radius-pill` | Pills, badges, switch track, progress | `999px` |
| `--radius-round` | Circles: radio, step number, switch thumb | `50%` |
| `--border-width` | Every ordinary edge | `1px` |
| `--border-width-strong` | Outline button, checkbox and radio marks, a refused field | `2px` |
| `--control-height` | Secondary button, field, pill, row; the smallest pointer target | `44px` |
| `--control-height-primary` | Primary and outline buttons | `48px` |
| `--focus-ring-width` | Width of the focus ring | `2px` |
| `--focus-ring-offset` | Gap between a control and its ring | `2px` |
| `--focus-ring-color` | Colour of the ring | `var(--color-accent-text)` |

#### Motion

| Token | Use | Value |
|-------|-----|-------|
| `--motion-duration-fast` | Hover, check, toggle | `120ms` |
| `--motion-duration-base` | The progress fill growing | `200ms` |
| `--motion-duration-slow` | The drawer and larger moves | `320ms` |
| `--motion-duration-loop` | One turn of a repeating motion (progress sheen; half of it for the busy mark and the travelling dashes) | `1600ms` |
| `--motion-easing` | Every transition | `cubic-bezier(0.2, 0, 0, 1)` |

#### Layout

| Token | Use | Value |
|-------|-----|-------|
| `--layout-switch-width` | Below it the panel becomes a drawer (read from script) | `1024px` |
| `--layout-panel-min-width` | The least width of the side panel | `380px` |
| `--layout-panel-share` | The panel's share of the window; the map column takes the rest | `33.3333vw` (a third) |
| `--layout-panel-width` | The side panel: a third of the window, and no less than its least width | `max(var(--layout-panel-min-width), var(--layout-panel-share))` |
| `--layout-map-max-width` | The map, the status area, the gallery page | `1020px` |
| `--size-map-area-min-height` | The least height of the map area, however short the window | `240px` |
| `--size-map-notice-width` | The widest a notice shown in place of the drop zone gets | `440px` |

#### Sizes of named parts and line widths

| Token | Use | Value |
|-------|-----|-------|
| `--size-top-bar-padding-block` | Top bar | `12px` |
| `--size-top-bar-padding-inline` | Top bar | `24px` |
| `--size-indicator-padding-block` | StatusIndicator | `4px` |
| `--size-indicator-padding-inline` | StatusIndicator | `10px` |
| `--size-indicator-mark` | The check or dash of a StatusIndicator | `12px` |
| `--size-step-header-height` | AccordionStep header | `56px` |
| `--size-step-number` | The numbered circle | `26px` |
| `--size-step-indent` | Step body, aligned with the title | `58px` |
| `--size-step-padding-inline` | Step header and body | `20px` |
| `--size-step-block-gap` | Between blocks of a step body | `12px` |
| `--size-step-block-gap-wide` | The wider gap between blocks | `14px` |
| `--size-row-height` | A RadioGroup row; a value line | `44px` |
| `--size-row-gap` | Between rows of a group | `2px` |
| `--size-row-padding-inline` | Rows and fields | `12px` |
| `--size-pill-padding-inline` | Pill button | `16px` |
| `--size-check` | Checkbox and radio mark | `18px` |
| `--size-check-dot` | The radio dot; the tick of a switch | `10px` |
| `--size-switch-width` | Switch track | `40px` |
| `--size-switch-height` | Switch track | `24px` |
| `--size-switch-thumb` | Switch thumb | `18px` |
| `--size-icon` | An icon in a button or a message | `20px` |
| `--size-icon-sm` | An icon set in a line of small text (field error, lock) | `16px` |
| `--size-badge-padding-block` | Badge | `2px` |
| `--size-badge-padding-inline` | Badge | `10px` |
| `--size-badge-icon` | The mark of a badge | `12px` |
| `--size-zoom-button` | Square zoom buttons of the map header | `44px` |
| `--size-legend-sample-width` | Legend sample | `40px` |
| `--size-legend-sample-height` | Legend sample | `16px` |
| `--size-legend-chip-padding` | Around a legend sample | `2px` |
| `--size-light-marker` | A light source on the map | `12px` |
| `--stroke-wall` | Wall line | `3px` |
| `--stroke-portal` | Portal line and its end bars | `5px` |
| `--stroke-casing` | Dark casing on each side of a line | `2px` |
| `--stroke-portal-dash` | Dash of a portal | `8px` |
| `--stroke-portal-gap` | Gap between dashes of a portal | `4px` |
| `--stroke-provisional-dash` | Dash of a wall that can still change | `6px` |
| `--stroke-provisional-gap` | Gap between dashes of a wall that can still change | `6px` |
| `--stroke-provisional-dot-gap` | Distance between the dots of a portal that can still change | `9px` |
| `--stroke-light-hollow` | Outline of a light source that can still change | `2px` |
| `--size-status-padding-block` | Status area | `14px` |
| `--size-status-padding-inline` | Status area | `16px` |
| `--size-feed-label-width` | Label column of a feed line | `64px` |
| `--size-feed-gap` | Between the label and the text of a feed line | `12px` |
| `--size-feed-mark` | The failure mark of a feed line | `13px` |
| `--size-feed-line-height` | Height assumed for a feed line not yet measured | `24px` |
| `--size-feed-height` | The feed, which scrolls within it | `240px` |
| `--stroke-progress` | Height of the progress bar | `6px` |
| `--size-dialog-width` | ConfirmDialog | `440px` |

#### Elevation

| Token | Use | Value |
|-------|-----|-------|
| `--shadow-overlay` | Drawer and dialog | `0 12px 32px rgb(0 0 0 / 0.35)` |
| `--z-drawer` | Drawer | `10` |
| `--z-dialog` | Dialog | `20` |

## Components

Props marked `?` are optional. Every example of text in a component comes from the caller;
no component holds a word of its own except the state words read by assistive technology.

### Button

`Button.tsx`. A native `button` (`type="button"` unless given). Accepts every `button`
attribute and `ref`.

| Prop | Type | Meaning |
|------|------|---------|
| `variant?` | `"primary" \| "secondary" \| "outline" \| "pill"` | Default `secondary`. Primary: accent fill, 48 px. Outline: 2 px edge, 48 px. Secondary: 1 px edge, 44 px. Pill: rounded, raised fill, 44 px |
| `iconOnly?` | `boolean` | A square button holding an icon; give `aria-label` |
| `busy?` | `boolean` | Shows a turning mark before the label, sets `aria-busy`, ignores activation |
| `disabledReason?` | `string` | Non-empty: unavailable, still focusable, the reason shown beneath and tied to it |
| `reasonHidden?` | `boolean` | Keeps that reason out of sight; it still describes the button. Only where the surroundings show why, as beside the zoom the map header states |
| `disabled?` | `boolean` | The native attribute: not focusable, no reason. Prefer `disabledReason` |

States: default, hover, focus, busy, unavailable with a reason (shown, or out of sight),
native disabled.
Keyboard: Tab to reach; Enter or Space activates. Busy and unavailable buttons take focus
and do nothing (a submit button does not send its form).
Note: with `disabledReason` the component renders the button and then the reason as a
sibling `span` (a block); place it in a wrapper when the parent is a flex row. For full
width pass `className` with `width: 100%`. Icons are inline SVG children drawn with
`currentColor`; the button sizes them to `--size-icon`.

### Switch

`Switch.tsx`. A native checkbox with `role="switch"`.

| Prop | Type | Meaning |
|------|------|---------|
| `checked` | `boolean` | The caller holds the state |
| `onChange` | `(checked: boolean) => void` | Never called while disabled |
| `label` | `string` | Visible text beside the switch; the accessible name |
| `labelHidden?` | `boolean` | Keep the name, hide the text |
| `icon?` | `ReactNode` | A small picture beside the track (`--size-icon-sm`, drawn with `currentColor`) that shows what the switch is for where the label is hidden, as the moon or sun of the theme switch in the compact top bar. Decoration: hidden from assistive technology, never the name |
| `disabled?` | `boolean` | Unavailable: focusable, announced, activation ignored |
| `disabledReason?` | `string` | Shown beside the switch while disabled |
| `describedBy?` | `string` | The identifier of a text of the caller's that describes the switch, such as a line of help beneath it; read before the reason |
| `ref?` | `Ref<HTMLInputElement>` | The input |

States: off (thumb left), on (thumb right, accent track, a tick), unavailable off and on.
Keyboard: Tab; Space toggles. A click on the label toggles too.

### Checkbox

`Checkbox.tsx`. A native checkbox; the whole row is the pointer target.

| Prop | Type | Meaning |
|------|------|---------|
| `checked` | `boolean` | The caller holds the value |
| `onChange` | `(checked: boolean) => void` | Never called while disabled |
| `label` | `ReactNode` | Visible text; the accessible name |
| `description?` | `ReactNode` | Further text beneath, tied with `aria-describedby` |
| `disabled?` | `boolean` | Unavailable: focusable, announced, the value shown does not change |
| `disabledReason?` | `string` | Shown beneath the label while disabled |
| `ref?` | `Ref<HTMLInputElement>` | The input |

States: unchecked, checked (fill and tick), hover, unavailable unchecked and checked (dashed
edge, the tick kept without the fill). Keyboard: Tab; Space toggles.

### NumberField

`NumberField.tsx`. A labelled `input type="text" inputMode="numeric"`: the caller receives
exactly what was typed and decides what is refused (a number input would hide it).

| Prop | Type | Meaning |
|------|------|---------|
| `label` | `string` | Visible label above the field; the accessible name |
| `value` | `string` | The text, as typed |
| `onChange` | `(text: string) => void` | After every change; nothing is refused here |
| `error?` | `string` | Non-empty: the refused state, with the message beneath |
| `hint?` | `string` | Lasting help beneath the field |
| `disabled?` | `boolean` | Cannot be changed (`readOnly` and `aria-disabled`); still focusable |
| `disabledReason?` | `string` | Shown beneath the field while disabled |
| `ref?` | `Ref<HTMLInputElement>` | The input |

States: empty (not an error), with a value, refused (2 px edge in the error tone,
`aria-invalid`, a mark and the message in a polite live region), unavailable.
Hint, reason and error are all tied by `aria-describedby`. Keyboard: Tab; typing.

### RadioGroup

`RadioGroup.tsx`. One single-choice list split into groups: native radios sharing one name,
each group a `fieldset` with its `legend`, the whole a `radiogroup`.

| Prop | Type | Meaning |
|------|------|---------|
| `name` | `string` | The name every radio shares |
| `label` | `string` | Accessible name of the list |
| `groups` | `{ id: string; legend: string; disabledReason?: string; options: { value: string; label: string; mark?: ReactNode; description?: string; trailing?: ReactNode }[] }[]` | `mark`: between the label and the description, for example a Badge. `description`: a few words at the right of the row. `trailing`: after it, for example a Badge. A group with `disabledReason` stays listed, cannot be selected, and says why in its legend |
| `value` | `string \| null` | The selected value, or none |
| `onChange` | `(value: string) => void` | Never called while locked |
| `locked?` | `boolean` | The whole list cannot be changed; the selection stays reachable |
| `lockedReason?` | `string` | Shown above the list with a lock mark while locked |

A row, from left to right on one line of `--size-row-height`: the radio mark; the label,
which takes the room there is and wraps within it when it is long; the `mark`; the
`description`, small and muted, at its natural width; then `trailing` at the far right. The
mark, the description and `trailing` never wrap and never move the label's start. The radio
is named by the label alone and described by the mark, the description, `trailing` and,
where there is one, the reason of its group, in that order.

States of a row: not selected, selected (accent ring and a dot), focused (ring around the
row), in a group that cannot be selected (dashed mark, faint text), locked (dashed mark;
rows other than the selected one are faint). A group that cannot be selected keeps every
row and every description, dimmed with the row; its legend reads "legend · reason" in the
legend's capitals.

The model list of the Model step is this component (FR-035 to FR-037): one group for each
provider, in the backend's order; a model's row is its name, its description when the
backend gave one (its speed, in the shipped configuration), and an accent Badge "Last used"
as `mark` on the model of the most recent trace: before the speed, in the row and in what a
screen reader reads (feature 004, FR-056, the owner's decision of 2026-12-14). A provider
without a key is a group that cannot be selected, with "no API key" as its reason. The step's header shows the selected model's name as its summary, also
while the step is unavailable.

Above the list, at the top of the Model step, stands the Switch "Segment the map" (feature
004, FR-004, FR-005), shown only when the backend offers segmentation. Beneath it one line
of help, muted and small, which the switch names with `describedBy`: "Cuts the map into
overlapping tiles and traces them one at a time. Slower and costlier; for large or detailed
maps." It is off at first and remembered between visits. While a trace runs, and while its
start is awaited, it is unavailable with the reason "It cannot be changed while a trace is
running." In the Tab order it comes before the list.

Keyboard: one Tab stop for the list, on the selected option or else the first selectable
one. Arrow Down and Right move to and select the next option, Arrow Up and Left the
previous, across groups, skipping groups that cannot be selected and wrapping at the ends.
In a locked list the arrows move focus and select nothing. Space selects the focused option.

### AccordionStep

`AccordionStep.tsx`. One numbered step: a heading holding a full-width `button`
(`aria-expanded`, `aria-controls`) and a `section` body.

| Prop | Type | Meaning |
|------|------|---------|
| `number` | `number` | Shown in the circle |
| `title` | `string` | In the heading face |
| `summary?` | `string` or `{ start, end }` | One line at the right of the header, with the whole text as its `title`. A string is cut short at its end with an ellipsis. In two parts, `start` is cut short and `end` is always shown, so a long text is shortened in the middle (step 1 passes a file name this way, keeping its ending and extension) |
| `state` | `"done" \| "current" \| "not_reached" \| "unavailable"` | See below |
| `unavailableReason?` | `string` | Shown beneath the header while `state` is `unavailable` |
| `open` | `boolean` | Whether the body is shown; "one open at a time" is the caller's rule |
| `onToggle` | `() => void` | Never called while unavailable |
| `children?` | `ReactNode` | The body, rendered only while open; a grid with `--size-step-block-gap` |
| `headingLevel?` | `2 \| 3 \| 4 \| 5 \| 6` | Default 3 |
| `ref?` | `Ref<HTMLButtonElement>` | The header button |

States, told by the circle's shape and in words for assistive technology: done (green fill),
current (accent fill with a ring around it), not reached (raised fill, solid edge),
unavailable (no fill, dashed edge, faint title; never open). Each open or closed.
Keyboard: Tab to the header; Enter or Space opens and closes. An unavailable header takes
focus and does nothing.

### Badge

`Badge.tsx`. A short label in a pill. Not interactive.

| Prop | Type | Meaning |
|------|------|---------|
| `tone` | `"neutral" \| "success" \| "info" \| "warning" \| "error" \| "accent"` | Sets fill and text. Accent: accent text on `--color-accent-bg` with an edge |
| `children` | `ReactNode` | The text; a badge always has text |
| `icon?` | `boolean` | A small mark before the text, a different shape for each tone (dot, check, letter, triangle, cross, star) |

Keyboard: none.

### Message

`Message.tsx`. An inline notice, shown where the thing it speaks of happened.

| Prop | Type | Meaning |
|------|------|---------|
| `tone` | `"info" \| "warning" \| "error"` | Surface, edge, and the icon's shape (circle, triangle, octagon); the tone's word is read before the title |
| `title` | `string` | The short statement |
| `children` | `ReactNode` | The explanation |
| `action?` | `ReactNode` | One control that recovers in place, such as a Button |
| `announce?` | `"polite" \| "assertive"` | Announced when it appears: polite is `role="status"`, assertive is `role="alert"`. Absent: not announced (use that inside a region that is already live) |
| `id?` | `string` | |
| `ref?` | `Ref<HTMLDivElement>` | |

Keyboard: the message takes no focus; the only stop is the `action`.

### StatusIndicator

`StatusIndicator.tsx`. A pill that names a thing and states one of two conditions.

| Prop | Type | Meaning |
|------|------|---------|
| `name` | `string` | What it is about |
| `ok` | `boolean` | Which state holds |
| `okText` | `string` | The words when `ok` |
| `notOkText` | `string` | The words when not |
| `compact?` | `boolean` | Shows the mark and the name alone; the words stay in the text, out of sight |

Reads as one phrase, "name · words". States: ok (check mark, green edge and text), not ok
(dash mark, neutral); each also compact, where the mark alone shows the state in view. The
top bar uses compact below `--layout-switch-width`, so that it stays on one line. The
compact top bar as a whole (the product name one size smaller, `--font-size-md`; indicators
without their words; the theme switch with its icon) belongs to the screen, in
`frontend/src/screen/TopBar.module.css` (`data-compact`), not to any component. Not a
control. Keyboard: none.

### Progress

`Progress.tsx`. A thin bar; the native `progress` element carries role, name and value.

| Prop | Type | Meaning |
|------|------|---------|
| `value?` | `number` | From 0 to 1, clamped. Absent: indeterminate |
| `label` | `string` | The accessible name; shown above the bar |
| `labelHidden?` | `boolean` | Keep the name, show no label |
| `active?` | `boolean` | Work is going on: motion, and `aria-busy`. Default: true when indeterminate, false otherwise |

States: determinate (one solid fill as wide as the fraction; a sheen crosses it while
active), indeterminate (a dashed band along the track; the dashes travel while active).
Under reduced motion both rest in their shape. Keyboard: none.

### ConfirmDialog

`ConfirmDialog.tsx`. A question with two answers on the native `dialog`, opened with
`showModal()`: the rest of the page is inert. Uses Button (outline for cancel, primary for
confirm).

| Prop | Type | Meaning |
|------|------|---------|
| `open` | `boolean` | Shown while true; the caller owns it, and both answers only ask |
| `title` | `string` | The question; names the dialog |
| `children` | `ReactNode` | What will be lost; describes the dialog |
| `confirmLabel` | `string` | |
| `cancelLabel` | `string` | |
| `onConfirm` | `() => void` | |
| `onCancel` | `() => void` | Also for Escape and any close the caller did not ask for |

Keyboard: focus starts on the cancel button, the answer that loses nothing. Tab and
Shift+Tab move between the two answers and stay inside. Enter or Space answers. Escape
cancels. When the dialog closes, focus returns to the control that had it before. If that
control is a text field (`text`, `search`, `url`, `tel` or `password`), the caret is put
after the text of the field: the answer may have replaced the text while the field was out
of reach, and a browser then leaves the caret before it, so what is typed next would come
first.

### FeedLine

`FeedLine.tsx`. One line of the feed, an `li`; the caller provides the `ul`. Memoised, and
skipped by the browser while off screen (`content-visibility`).

| Prop | Type | Meaning |
|------|------|---------|
| `kind` | `"reasoning" \| "tool_call_succeeded" \| "tool_call_failed" \| "item_ignored" \| "change"` | A failed tool call carries a mark and `failedText` in the error tone; an ignored item is set in italics, muted; a change carries its own mark and its text is semibold |
| `label` | `string` | The faint left column, `--size-feed-label-width` wide |
| `children` | `ReactNode` | The text, in the monospace face; wraps |
| `failedText?` | `string` | The word beside the failure mark |

A `change` line says that items already on the map were changed, removed, or cut by an
opened wall (feature 004, FR-043). Before its text stands a mark of two arrows, one each
way, in the muted text colour at `--size-feed-mark`, hidden from assistive technology; the
words are the caller's and say what changed, so the line is understood without the mark.
The text is set semibold, so that a change stands out among the reasoning lines in either
theme without a colour of its own.

Keyboard: none. Put the list in a scrolling box of `--size-feed-height`; make that box
focusable if it scrolls.

### Legend, and the map marks

`Legend.tsx`. The three kinds of traced geometry, each as a chip of the map surface holding
the mark the map draws, beside its label; and a fourth entry, the provisional look, a broken
wall and a hollow light source on one chip.

| Prop | Type | Meaning |
|------|------|---------|
| `wallLabel` | `string` | |
| `portalLabel` | `string` | |
| `lightLabel` | `string` | |
| `provisionalLabel` | `string` | Names the look of an item that is placed and not yet accepted; the screen says "Can still change" |

`marks.tsx` exports the SVG pieces the map must draw, so a mark means the same in both
places. Each is placed inside an `<svg>` and drawn in its user units; line widths do not
scale with the picture.

| Piece | Props | Shape |
|-------|-------|-------|
| `WallMark` | `a: MarkPoint; b: MarkPoint; state?: MarkState` | One solid line over a dark casing |
| `PortalMark` | `a: MarkPoint; b: MarkPoint; barLength: number; state?: MarkState` | A thicker dashed line with a solid bar across each end |
| `LightMark` | `position: MarkPoint; size: number; state?: MarkState` | A filled diamond with a dark edge, and nothing around it |

`MarkPoint` is `{ x: number; y: number }`. `MarkState` is `"provisional" | "accepted"`;
left out, a mark is accepted and drawn as above.

**Provisional marks** (feature 004, contract 1.1.0, `state: "provisional"`): an item the
team placed and has not yet accepted. It keeps the shape, the place, the colour and the
casing of its kind, and differs only in its line or its fill, never by a colour:

| Piece | Provisional shape | Tokens |
|-------|-------------------|--------|
| `WallMark` | A broken line, square ends | `--stroke-provisional-dash`, `--stroke-provisional-gap` |
| `PortalMark` | A row of round dots between the two solid end bars | `--stroke-provisional-dot-gap` |
| `LightMark` | A hollow diamond: its outline in the light colour over a wider casing, no fill | `--stroke-light-hollow` |

Each group carries `data-state`. When an item is accepted the map redraws it with the
accepted mark; nothing else about it moves. The geometry colours are the same in both themes
and are drawn only on the map surface or a casing. Keyboard: none.
