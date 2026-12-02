# Desktop Design System

Conventions for the Electron desktop app (`apps/desktop`). Read this before
adding a component, overlay, or style. The rule of thumb: **one source per
concern, tokens over literals, flat over boxed.** If you reach for a raw color,
a one-off shadow, a bespoke button, or a hardcoded `px-*` on a control — stop,
there's already a primitive for it.

This file owns the visual and interaction contract. Read
[`AGENTS.md`](./AGENTS.md) for architecture, state, resolver, transport, and
testing rules.

This doc contains two kinds of content, maintained differently:

- **Principles** (flatness, intent, feedback, motion, cancellation) are durable.
  They hold as components come and go.
- **Named contracts** (tokens, `Button` variants, primitive names) are the
  design system's current API. They are maintained _with_ the code: if you
  change a primitive, token, or variant, update its entry here **in the same
  change** — a stale name in this file is a bug, exactly like a stale type.

When a rule and the code disagree, fix whichever is wrong rather than forking a
one-off at the call site.

## Principles

1. **Flat, not boxed.** No card-in-card, no divider borders inside a panel.
   Group with whitespace and a single hairline, never nested rounded boxes.
2. **Borderless elevation for floating panels.** Overlays float on
   `--beam-elevation-popover` + a `--beam-border-hairline` hairline, not thick
   framed boxes. In-panel structure may use token hairlines sparingly.
3. **One primitive per concern.** One `Button`, one set of control variants,
   one `SearchField`, one `Loader`, one `ErrorState`. Migrate onto them; don't
   fork.
4. **Tokens, not literals.** Reference CSS vars (`--ui-*`, `--beam-elevation-*`,
   `--theme-*`), never raw hex / ad-hoc rgba in components.
5. **Style lives in the primitive.** Variants and sizes own padding, radius,
   color, chrome. Call sites pass a `variant`/`size`, not `className` overrides
   that re-specify those.
6. **Intent before automation.** Surface useful actions and previews, but do not
   open panes, move focus, or navigate because a tool happened to produce
   something.
7. **Immediate feedback.** Direct manipulation updates the view first. Network
   or disk persistence reconciles afterward and rolls back visibly on failure.

## Information architecture

- **Chat is the home surface.** The transcript and composer stay primary; tools,
  previews, files, review, and terminal complement the conversation.
- **Pages are durable destinations.** Chat, Skills, Messaging, and Artifacts
  remain in shell chrome. Do not hide a distinct product noun inside an
  unrelated page.
- **Route overlays are short tasks.** Settings, Command Center, Cron, Profiles,
  Agents, and Starmap render as `OverlayView` cards and return to the previous
  route on close. Model/session pickers and dialogs layer above the current
  surface; they are not navigation stacks.
- **Panes are working context.** Preview, files, review, and terminal remain
  attached to the current task. Their state survives temporary hiding and chat
  switches where the underlying tool is meant to persist.
- **One action, one home.** A command may have keyboard, palette, and visible
  affordances, but they invoke the same action and state. Do not fork behavior
  per entry point.
- **Projects own workspace cwd.** Use Sidebar → Projects for local folders and
  worktrees; do not reintroduce a per-session/right-sidebar folder-picker flow.

Profile icons and condensed profile rows offer **Open in new window** and
**Set as default** in their existing context menus. Opening a profile creates a
full peer window without switching the source window. The desktop default
applies at startup and to generic new chats; explicit profile/project actions
and profile-specific windows keep their own destinations. Changing the default
does not move existing sessions or replace the active conversation.
Ordinary **New Window** (`⌘⇧N` / `Ctrl+Shift+N`) inherits its opener's device and
profile only at startup, not as a window-specific default. Later device/profile
selections remain authoritative for new chats unless a desktop default is set.

Navigation must preserve context. A background session finishing, a tool result
arriving, or a project refresh may update badges and cached data; it must not
replace the foreground transcript or steal focus.

## Surfaces & elevation

Floating panels (base `Dialog`, route overlays, boot/install/update surfaces,
model-picker, onboarding, prompt overlays, notifications) use:

```
var(--beam-elevation-popover)   /* downward-weighted, layered contact→ambient falloff */
border-(--beam-border-hairline) /* hairline for overlays over unknown fills */
```

Both are CSS vars in `src/styles.css` — tune in one place, everything inherits.
Don't add per-overlay `shadow-[…]` or `border-(--ui-stroke-secondary)`
one-offs; if the elevation or the hairline needs to change, change the token.

Menus and popovers use their own shared `shadow-md` +
`--ui-stroke-secondary` primitive treatment. Every floating list —
`DropdownMenu`, `Select`, and Popover + cmdk pickers
(`<PopoverContent variant="menu">` + `<Command variant="menu">`) — paints
through `src/components/ui/menu.ts`, so a list reads the same wherever it
opens. Typed fields with suggestions use `ComboboxInput`, never
`<input list>` + `<datalist>` (Chromium paints that as its own OS popup).

Drag affordances may use tokenized
dashed targets and local blur. These are semantic surface classes, not licenses
for call-site shadow or border inventions.

**Queued cards:** `CardStack` (`src/components/ui/card-stack.tsx`) consumes a live,
keyed list, retaining the current item when more arrive. Inline and floating
approvals and both toast placements share its gesture handling and geometry.
The Cursor-reference treatment uses one 96%-scale silhouette 7px above the
front, 220ms promotion, and 180ms upward clearance; no rotation or lateral throw
on button/keyboard decisions. Consumers supply the existing surface tokens and
own the exact-request response. Gestures never grant approval. Departing cards
are immediately inert; toasts can expand to the full live list. One persistent
transcript-level host owns approvals, independent of tool rows and assistant
message boundaries. Prepared approvals can precede tool.start: execution must
not relocate or remount the stack. While approvals remain, a real activity line
above the cards changes from awaiting approval to current-turn command status;
represented execution rows appear only when explicitly expanded. Empty text
continuations must not introduce paragraph gaps. Keep inline approvals beside
the conversation and let genuine content scroll normally; do not inject padding
or write scroll offsets to pin the decision. Preview this order with delayed
start and completion events, not pre-created tool rows. Final approval removal
retires both the painted card and its measured layout footprint; restoring tool
rows must not insert their full height before the outgoing stack can settle.
No completion callback may clear the measurement of a newly arrived card.
Reduced motion settles immediately without retaining empty clearance.

## Window background behavior

Settings → Appearance → Window layout offers **Minimize to tray**, off by default and
local to this desktop installation. When enabled, minimizing ordinary windows
hides them without stopping their work. Close, Alt+F4, and Cmd+Q keep their
normal behavior. The tray's **Show Beam** restores hidden windows;
**Quit Beam** keeps the ordinary active-work confirmation and teardown.
On macOS the tray lives in the menu bar; the Dock icon hides only when no normal
window remains visible and returns on restore. If the tray is unavailable,
ordinary minimize/close behavior is retained rather than hiding an unreachable app.

## Window glass

Glass defaults to **29% Tint, Sidebar only** in both light and dark appearances.
Fade defaults to zero so the content column and text stay opaque. Native frost
keeps its platform/appearance defaults. Explicitly saved settings take precedence;
changing defaults must not overwrite a user's existing choices. The shared
`apps/shared/src/translucency.ts` resolver owns these defaults for both the
renderer and Electron's first window paint.

## Stroke & color tokens

| Token                                                                | Use                                                                                         |
| -------------------------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `--ui-stroke-primary…quaternary`                                     | hairlines, in descending strength                                                           |
| `--ui-stroke-tertiary`                                               | the default in-panel divider / list hairline — and every bordered surface in the transcript |
| `--beam-elevation-card`                                              | in-page panel lift                                                                          |
| `--beam-elevation-popover`                                           | floating overlays, dialogs, toasts, HUD, composer dock                                      |
| `--beam-border-hairline`                                             | the overlay hairline (pairs with `--beam-elevation-popover`)                                |
| `--ui-text-primary / -secondary / -tertiary`                         | text hierarchy                                                                              |
| `--ui-bg-quaternary`                                                 | soft control fill (secondary button)                                                        |
| `--ui-widget-surface-background`                                     | fill for inline chat widgets (`WIDGET_SHELL_CLASS`)                                         |
| `--chrome-action-hover`                                              | hover fill for quiet controls                                                               |
| `--theme-primary`, `--ui-accent`                                     | brand/accent                                                                                |
| `--beam-canvas`, `--beam-surface-sidebar`, `--beam-surface-elevated` | the optical dark scale's three surface rungs                                                |
| `--beam-text-primary / -secondary / -muted`                          | its ink ladder (never `#FFF`)                                                               |
| `--beam-border-hairline`, `--beam-border-subtle`                     | its two stroke weights                                                                      |
| `--beam-accent-sapphire`, `--beam-accent-amber`                      | its two semantic accents                                                                    |

The `--beam-*` scale is the zero-eye-strain contract (styles.css, restated
under `.dark`; the same hexes seed `beam-dark`'s dark palette in presets.ts). Two
refusals define it: no `#000` canvas, because pure black is the maximum
luminance-difference backdrop there is and bright text on it halates; no `#FFF`
ink, because `--beam-text-primary` is ~88% luminance and carries the same weight
without the afterimage. Reach for these when building a surface from scratch;
they track the dark appearance, not the skin's seed chain. Pair them with
`.beam-transition` (colour-only state changes, 120ms) and `.beam-focus-aura`
(border + 3px sapphire halo on `:focus-within`) so a new surface feels like the
rest.

Never hardcode `border-gray-*`, `bg-white`, `text-black`, etc. The brand mark's
two baked tiles (white in light mode, `#0d1117` in dark) are the sanctioned
literals (the mark needs a fixed backdrop).

## Buttons — one component

`src/components/ui/button.tsx` is the single source. Pick a `variant` + `size`;
do **not** pass `h-*`, `px-*`, `py-*`, or icon-size overrides.

**Variants:** `default` (primary), `destructive`, `secondary` (soft fill —
the default non-primary look), `outline` (transparent + 1px inset ring, no
fill/shadow), `ghost`, `floating` (a control loose from any surface — opaque
popover fill + `shadow-md`, hover lifts the glyph only), `link`, `text`
(boxless quiet inline — "Cancel", "Clear"), `textStrong` (bold underlined
inline affordance — "Change", "Open logs").
`grip` is the quiet, fill-free drawer handle; pair it with size `grip` for a
48×16 hit area around a small horizontal ridge.

**Sizes:** `default`, `xs`, `sm`, `lg`, `inline` (flush, zero box — for buttons
that sit inside a heading/sentence; replaces `h-auto px-0 py-0`), `micro`
(status-stack/table-footers), and the icon family `icon` / `icon-xs` /
`icon-sm` / `icon-lg` / `icon-titlebar`.

**Tooltips only when hover teaches something new.** `<Tip>` is for discovery,
not a tax on every icon. Ask: does hover reveal something the user cannot
already see or infer? If not, skip the tip; keep an `aria-label` for a11y.

Tip unlabeled chrome when the job (or a keybind / truncated path / host /
other detail) is not already on screen — toolbar / titlebar / statusbar icons,
`TipKeybindLabel` shortcuts, ownership chips, unlabeled icon grids.

Do **not** tip:

- Menu triggers (kebabs / ⋯ / `ActionsMenu` / `DropdownMenuTrigger`) — the
  affordance is "open menu"; verbs live in the menu. Never tip
  `"Actions for ${row title}"` / `"Project actions"` / `"Actions"`.
- Close / dismiss X buttons — the glyph is the label (`aria-label` only).
- Controls whose visible label already says what the tip would ("click to…",
  paraphrases of the same words, timer labels restating "Running").

Never use native HTML `title=` on buttons — unstyled, ~500ms OS delay, clashes
with the themed `Tip`. `src/components/ui/__tests__/no-native-title.test.ts`
fails on any `<button>` / `<Button>` that still carries `title=`.

**Tooltip timing.** A hover is not a click — the cursor crosses triggers on
the way somewhere else. `Tip` waits 200ms before the first open so a sweep
does not flash a trail. After a tip has opened the page is warm: the next
trigger within 300ms opens instantly. The cooldown starts on close, so a
hover a second later waits again. Once triggered, entrance has no animation.
Exit fades over 100ms and moves 0.125rem toward the anchor; reduced motion
disables the exit animation. `OverflowTip` stays on its own longer delay
(list titles must not trail while scanning). Bubbles use a 0.25rem radius.

**Tooltip placement.** Choose intent through `placement`: `control` above (default), `toolbar` below, `row` to the right, and `left-rail` / `right-rail` inward. Explicit `side` and `align` override the preference. Radix flips and shifts for collisions, keeps the arrow attached, and hides detached triggers. Controls and toolbars use their owning pane as a boundary; row descriptions and rails may extend into the window. Use `boundary="viewport"` for an intentional escape. Short labels size to content; descriptions wrap within 24rem and the available space, in one rounded bubble.

**Slash descriptions.** Keep autocomplete rows single-line and ellipsized, but reveal the complete catalog description to the right of the hovered row. Use the shared bounded tooltip, collision padding, and word wrapping; it must not intercept row selection. Catalog and completion producers preserve the full author-supplied description.

**Model search.** Model filters and their highlighted labels treat hyphens, dots, underscores and spaces equivalently. Preserve original label spelling inside marks. The shared highlighter remains literal for other surfaces such as the command palette; model callers explicitly opt in. Model identifier search does not use dictionary spellcheck.

**Keybind hints in tooltips.** On a tipped button bound to a rebindable hotkey,
use `<TipKeybindLabel actionId="..." />` — it reads the i18n label and the
current combo from `$bindings`. Pass `text={...}` only when the label is
context-dependent (e.g. "Show" / "Hide"). Never hardcode combos; always use
`useKeybindHint` or `TipKeybindLabel`.

Notes:

- Text buttons are square (no radius) and sized by padding + line-height (no
  fixed heights). Only icon buttons carry the shared 4px radius.
- SVGs inherit `size-3.5` (`size-3` at `xs`). Don't re-set icon size.
- Polymorph with `asChild` when the button must render as a link/Slot.

## Badges — one component

`src/components/ui/badge.tsx`. Variants: `default` (tinted primary), `muted`,
`warn`, `destructive`, `outline`, `solid` (primary fill — icon-corner counts).
Sizes: `default`, `xs`, `overlay` (titlebar glyph counts).

## Profile rail

The profile rail keeps its create/import actions outside the scrolling squares.
Clipped horizontal edges reuse `edgeMask(edges, 'x')` from `fade-scroll.tsx`;
the default axis remains vertical for `FadeScroll`. Fitting content is unmasked,
and profile drag gestures temporarily remove the mask so the dragged square stays legible.

## Context-sensitive dialogs

Sudo password dialogs keep the backdrop unblurred (`DialogContent`'s
`blurBackdrop={false}`) and show the complete, selectable command before the
password field. Long commands wrap and scroll; missing backend context is
explicit, never inferred from another tool row. Other dialogs retain the shared
blurred backdrop.

## Form controls

- **`controlVariants`** (`src/components/ui/control.ts`) is the shared shape for
  `Input` / `Textarea` / `SelectTrigger`. New text-entry controls compose it.
- **`SearchField`** — borderless, underline-on-focus, auto-width. The only
  search input. Don't build boxed search bars; don't wrap it in a bordered tile.
  Empty lists hide their search field.
- **`SegmentedControl`** — the choice control for small mutually-exclusive sets
  (color mode, tool-call display, usage period). Replaces radio piles and
  pill rows.
- **`Switch`** (`size="xs"`) — bare, with `aria-label`. No bordered text wrapper.
- **`FanMenu`** (`src/components/ui/fan-menu.tsx`) — one hub control that
  fans sibling toggles out on hover: `direction` `vertical` | `horizontal`
  (split around the hub) | `arc`. Discs are `Button` `floating` off /
  `default` on; tips face outside the fan according to its geometry. Use it where a row of rarely
  touched toggles is costing input width (the composer's voice controls).

## Layout

- **Gutters:** `PAGE_INSET_X` (`src/app/layout-constants.ts`) for page side
  padding; `PAGE_INSET_NEG_X` to bleed a child to the edge. Don't hardcode
  `px-6`/`px-8` on pages.
- **Master/detail overlays:** `OverlaySplitLayout` + `OverlaySidebar` /
  `OverlayMain`. Cron, profiles, etc. ride this — don't rebuild a titlebar
  shell.
- **Settings subpages:** `OverlayNav` keeps navigation and disclosure separate:
  labels navigate; the shared `DisclosureCaret` button opens a branch without
  changing the page. Active paths reveal automatically, inactive paths stay
  folded unless manually opened. General comes first wherever present; parent
  labels and parent URLs open the first ordered subpage, never an overview or
  the last visited child. Explicit child links retain their destination;
  every parent and child uses the same Settings breadcrumb, without a duplicate
  icon-and-title heading. Page-level `SectionHeading page` retains actions and
  counts under breadcrumb-owned chrome; embedded callers keep their headings.
  Narrow windows keep every destination available in the shared navigation dropdown.
  Search and saved field links resolve to the owning child before highlighting.
- **Rows:** `ListRow` (settings `primitives.tsx`) for label/description/action
  rows. Flat, flush-left; no per-row indentation that fights flush headers.
- **No dividers between rows** unless the list genuinely needs them; prefer
  spacing. When you do need one, it's a single `--ui-stroke-tertiary` hairline.

## Panel titlebars

Top-edge panels extend into the native titlebar band. **One band, one height:**
`TITLEBAR_HEIGHT` (38px) is the window's whole top row — the sidebar header, every
top-edge zone header, the native Window Controls Overlay (Electron's copy of the
constant) and the WSLg caption hitboxes all read it, so no column starts a pixel
taller than its neighbour. **One rule under it:** each top-edge header paints
`titlebarBandLineClass` at `TITLEBAR_HEIGHT - 1`, so the sidebar's header and the
canvas's header draw a single continuous `--beam-border-subtle` hairline rather
than two `border-b`s that jog at the column seam. The left header's padding is the
`--panel-titlebar-left` measurement (12px inset, collapse toggle on the sidebar's
own gutter), and the header sits on the 38px baseline at any sidebar width.

Their tab strips remain inside their own zones so tab drops, focus, and split
boundaries use the same geometry. Panels without room beside the measured window
controls place their tabs on a full-width row below the controls. Minimized row
groups use vertical restore rails, including groups with multiple tabs, and a
minimized row group also paints the band rule itself (it has no horizontal
header). Sidebar buttons and shortcuts restore minimized or fully hidden side
groups without changing the selected tab. Lower panels keep local headers. Empty
header space moves the window; tabs and actions remain no-drag, with
native-control space reserved from the existing traffic-light and Window Controls
Overlay measurements.

Tabs are **sentence case** (`New Session`, not `NEW SESSION`) at 12.5px/medium with
14px horizontal padding: a tab names a destination, it isn't a section header. The
active tab is marked by a 2px `--beam-accent` (sapphire) bar in its own last two
rows, sitting directly on the band's rule — no heavy underline, no layout cost.
Idle tabs sit at `--beam-text-secondary` and lift to `--beam-text-primary` on
hover through `.beam-transition`. The `+` affordance stays beside the last tab,
never floated to the far edge — except on the sidebar's segmented switcher,
which has no trailing `+` at all (see "The sidebar column").

On Windows/Linux/WSLg a 1px × 16px `#222630` rule with 8px of margin separates the
last utility tool from the OS captions (`titlebarShowsCaptionDivider`); its width
joins the reserved cluster width so headers never slide under it. macOS omits it:
traffic lights are on the left, and on fullscreen they're gone entirely.

The left cluster shows sidebar, settings, layout editor, and HUD controls. Flip
and the right-sidebar toggle sit on the right; haptics remain in settings.
In Simple interface mode only sidebar, settings and the layout editor render,
and the reserved cluster width shrinks with them (`TITLEBAR_FIXED_TOOLS` is the
one table both the buttons and the width reservation read).
Holding Cmd (Ctrl off macOS) reveals small slot numbers over the target strip's
status dots after 400ms, without changing tab widths. Hints follow the same
binding and hovered/focused-zone resolver as the number shortcuts.

Tab close buttons fade the label with a content mask, not a painted gradient.
The tab reads its surface token directly so glass tint is painted only once.

## The sidebar column (Zone B)

The left column is system views on top, session history below, and the profile
rail pinned to the bottom. It reads top-to-bottom in that order, and its
controls answer three different questions — so they must not look alike.

- **The `Sessions | Bots` switcher is a segmented pill, not tabs.** It is the
  sidebar group's `PaneTabStrip` rendered with `segmented` (same element, so
  drag, key hints and selection survive): a 30px track
  (`bg-black/25`, `rounded-[7px]`, `p-[3px]`) holding raised pills — active
  `--beam-surface-elevated` + 1px `rgba(255,255,255,0.05)` + `rounded-[5px]`,
  idle transparent and lifting to `--beam-text-primary` on hover. A second
  bottom indicator one column left of the workspace strip reads as the same
  control disagreeing with itself. The row around it is 34px so the pill keeps
  2px of air above and below.
- **One creation symbol per column.** The segmented strip renders no trailing
  `+`: `New session` is the sidebar's creation affordance.
- **`New session` is an action, not a destination.** 34px, sapphire tint
  (`rgba(76,141,255,0.08)` fill, `0.20` border, `0.14`/`0.32` on hover),
  `rounded-[7px]`, `--beam-text-primary` label, and right-aligned `Ctrl`/`N`
  keycaps (`kbd` variant `keycap`: `#141820` fill, `#2A303C` border, 11px,
  `1px 5px`, `rounded-[4px]`) — opaque, because a shortcut hint nobody can read
  is decoration. `mb-3` separates it from the destinations below it.
- **Destinations are quiet.** 32px rows (`h-8`, `px-2.5`, `gap-2.5`,
  `rounded-md`, 13px), `--beam-text-secondary` → `--beam-text-primary`; hover
  fill is 4% of `--ui-base`, current is 7% — mixed from `--ui-base` so the wash
  flips with the theme instead of vanishing in light mode. No borders. A 1px
  `--beam-border-subtle` rule with `my-3` closes the list and says the session
  history below answers a different question.
- **Empty states are placeholders, not landmarks.** "No sessions yet" at 12px
  `--beam-text-muted` with a 30px bordered way out (`#262B36` on `#161920`),
  and no second creation glyph.
- **The bottom bar is the profile rail**, not a utility tray: its squares are
  the profile/connection switcher (a fleet may show several), so its `+` adds a
  _profile_, not a session, and it keeps the active profile's fill. There is no
  separate 40px utility footer in this app.

## Center stage canvas & hero restraint (Zone C)

An empty conversation greets the user with low-glare presence, balanced
typographic lines, and immediate tactical entry points.

- **The `BEAM` wordmark is a subdued watermark, not a billboard.** Scaled
  down by ~50% (capped at `max-w-[380px]`, font-size ceiling `4.8rem`, letter
  spacing `0.07em–0.08em`) with no harsh `mix-blend-plus-lighter` or bright white
  text. The lettering wears a vertical gradient watermark:
  `linear-gradient(180deg, rgba(226, 230, 238, 0.28) 0%, rgba(226, 230, 238, 0.08) 100%)`
  in dark mode, softly clipped to text via `-webkit-background-clip: text` and
  `-webkit-text-fill-color: transparent`. In light mode it resolves cleanly to
  `rgba(15, 23, 42, 0.25)` → `0.08`.
- **Subtitle rags are balanced.** The greeting copy is constrained to
  `max-w-[440px]`, styled in 13.5px `--beam-text-secondary` at line-height
  `1.6`, and balanced across lines with `text-balance` (`text-wrap: balance`)
  so single words never dangle on their own row.
- **Tactical quick-action pills.** A centered row of 32px pill buttons
  (`h-8`, `px-3.5`, `rounded-full`, `--beam-surface-elevated` fill,
  `--beam-border-hairline`, 12.5px medium `--beam-text-secondary`, hover
  lift via `.beam-transition`) sits 24px (`mt-6`) below the subtitle,
  offering direct action:
  1. `Open repository` (`folder` icon) — opens the project/workspace folder dialog.
  2. `Debug an issue` (`bug` icon) — seeds the prompt composer and moves focus to it.
  3. `Explore capabilities` (`zap` icon) — navigates directly to the Capabilities view.

## Multi-Line Command Composer Card Architecture (Zone D)

The command composer is an elevated physical card anchored at the bottom of the canvas,
transitioning from a cramped single-line strip into a clear two-row progressive workstation.

- **Constrained card geometry & machined elevation.** The composer container is constrained
  to `max-width: 780px` (`max-w-[780px]`), spanning `calc(100% - 64px)` centered horizontally
  (`mx-auto`), elevated 20px (`mb-5` / `bottom-5`) above the bottom edge. The card sits on
  `var(--beam-bg-elevated, #171B22)`, framed by a 1px `var(--beam-border-hairline)` border,
  a subtle top inner specular shelf (`box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.05)`),
  and 12px border radius (`rounded-xl`). When focused, the card lights with `.beam-focus-aura`
  (`box-shadow: 0 0 0 1.5px var(--beam-accent, #4C8DFF), inset 0 1px 0 rgba(255, 255, 255, 0.08)`).
- **Row 1 (Top): Multi-line auto-expanding editor.** Sits full width inside card padding
  (`px-4 pt-3.5 pb-2`). Scales smoothly from single-line query height (min-height 28px) up
  to 200px before internal scrolling. Typography is 14px (`text-sm`) at line-height 1.5
  in `var(--beam-text-primary, #E2E6EE)`, with calming `var(--beam-text-muted, #5C6475)`
  placeholder guidance ("Ask Beam anything, @ for context, / for commands..."). The text caret
  is standardized to sapphire blue `caret-color: var(--beam-accent, #4C8DFF)`, banishing
  high-contrast neon glare.
- **Row 2 (Bottom): Action toolbar.** A dedicated horizontal control deck separated by a subtle
  top hairline divider (`px-3.5 pb-3 pt-1 border-t border-[rgba(255,255,255,0.03)]`):
  - **Left context cluster:** Context attachment uses a dedicated paperclip icon button
    (`Codicon name="attach"`, 28×28px, `var(--beam-text-secondary, #8E96A8)`, tooltip "Attach file or context (@)"),
    eliminating the conflicting `+` symbol. Beside it sit compact 12px pill controls for
    Model Selection and Reasoning Effort (`🧠 Medium ⌄`) with 6px rounded corners and a 4%
    translucent resting background (`rgba(255, 255, 255, 0.04)`).
  - **Right dispatch cluster:** Clean microphone icon (`🎙`) for voice dictation/conversation,
    followed by the primary dispatch button: a circular 30×30px button that rests disabled in
    idle with a muted arrow on `rgba(255, 255, 255, 0.08)`, and transforms to solid sapphire
    blue `var(--beam-accent, #4C8DFF)` with a bright white arrow and hover lift via
    `.beam-transition` when input is present.

## Telemetry Status Bar & Windows Native Polish (Zone E)

The bottom telemetry strip anchors the application with a quiet, reliable 26px baseline across
the full width of the window, balancing operational telemetry with Windows native ergonomics.

- **Calibrated status bar baseline (26px height).** Set to exact fixed height of 26px (`h-[26px]`,
  `min-h-[26px]`, `max-h-[26px]`). Top border is a continuous `1px solid var(--beam-border-subtle, #1E222A)`
  spanning 100% of the window bottom. Background matches the secondary surface `var(--beam-bg-sidebar, #12151A)`.
  Padding is strictly calibrated to horizontal 10px (`px-2.5`) and vertical 0. Typography defaults
  to 11.5px (`text-[11.5px]`) in `var(--beam-text-muted, #5C6475)`.
- **Interactive amber setup pill.** When the backend or gateway requires configuration, harsh
  neon-orange text is replaced by a soothing, warm amber action pill:
  - Text: `var(--beam-warning, #E5A93C)`.
  - Background: `rgba(229, 169, 60, 0.08)`.
  - Border: `1px solid rgba(229, 169, 60, 0.22)`.
  - Border radius: 4px (`rounded-[4px]`).
  - Padding: `1px 7px` (`py-[1px] px-[7px]`).
  - Label: `⚠ Backend not configured · Set up →`.
  - Hover state: Background `rgba(229, 169, 60, 0.14)`, border `rgba(229, 169, 60, 0.35)` via `.beam-transition`.
  - Click handler: Directly navigates to the Backend Configuration dialog / Settings pane (`SETTINGS_ROUTE`).
- **Ready state (Normal Operation).** When connected and healthy, the status bar displays an
  ambient, reassuring ready indicator:
  - Dot: 6×6px circle in `#3FB950` with subtle glow (`shadow-[0_0_6px_rgba(63,185,80,0.5)]`).
  - Label: `Beam Gateway Connected` in `var(--beam-text-secondary, #8E96A8)`.
- **Windows native modifier purge.** On Windows and Linux (`process.platform === 'win32'` or user-agent detection),
  macOS Apple glyphs (`⌘`, `⌥`, `⇧`) are purged from keycaps, shortcuts, hints, and tooltips,
  standardizing on `Ctrl`, `Alt`, and `Shift`.
- **Clean release version badge.** Strips developer git noise (`.dirty`, commit hashes, raw branch names)
  from the resting status bar display, rendering as a clean monospace badge `v0.1.0` (or `v0.1.0 (beta)` / `(alpha)`)
  in `font-mono text-[11px] text-[var(--beam-text-muted,#5C6475)]`. Hovering reveals complete
  build provenance (Git commit hash, Electron version, Node version) for diagnostics without visual clutter.


Sticky user messages clip covered scrolling content, including the gap above
them. Their wrappers stay unpainted; only the rounded user bubble owns a fill.
Clipping follows the pinned prompt and its live height without changing layout,
so glass and message-bubble transparency do not reveal scrolling text.

## Feedback & empty/error/loading states

- **Loading:** `Loader` (`src/components/ui/loader.tsx`) — animated math/ascii
  curves (`lemniscate-bloom` for long ops). Never ship the literal text
  "Loading…".
- **Errors:** `ErrorState` + the canonical `ErrorIcon` (no bg chip). One look
  for the React boundary, in-dialog errors, and the boot-failure banner. Pass
  nodes for title/description so Radix `DialogTitle`/`Description` can flow
  through for a11y.
- **Logs:** `LogView` — no bg, hairline border, tight padding, small mono.
  Every place we surface raw logs uses it.
- **Empty:** `EmptyState` for plain page bodies; `PanelEmpty` for overlay
  master/detail empties with an icon and action. Don't hand-roll a third
  centered empty.
- **Confirmation:** `ConfirmDialog` is the only way we ask "are you sure". It
  opens focused on Confirm, so `Enter` confirms and `Esc` cancels, and it owns
  the pending → done → close beat and the inline error — a call site passes an
  async `onConfirm` and nothing else. A third way out (e.g. "Remove from
  sidebar" beside "Delete worktree") goes in the one `secondaryAction` slot.
  Never `window.confirm`: it's an unstyled blocking Chromium modal. A handler
  that wants the answer inline instead of a mounted dialog calls `confirm()`
  from `src/store/confirm.ts`, which renders this same primitive through the
  single `ConfirmHost` at the shell — the way `notify()` backs notifications.

## Chat typography

Appearance → Typography keeps **UI Scale** as whole-window zoom (100% by
default). **Chat Text Size** is a separate desktop-local multiplier (110% by
default) on conversation text and the composer editor, including floating and
inline-edit composers.
It does not resize the sidebar, settings, toolbars, media, or pane geometry.
Conversation size and line-height tokens are derived inside the transcript/editor
from their root base tokens; do not multiply the global tokens or nest CSS zoom.

## Chat, tools & boot surfaces

- The transcript and composer are built on `@assistant-ui/react`. Extend the
  existing components under `src/components/assistant-ui` and
  `src/app/chat/composer`; do not fork a second markdown, message, tool-call, or
  approval renderer for one feature.
- **Inline widgets** — a tool result that renders as a panel the user reads or
  acts on (clarify, artifact card) wears `WIDGET_SHELL_CLASS`
  (`src/components/chat/widget-shell.ts`): shared radius, the
  `--ui-widget-surface-background` fill, no border. Its actions sit _outside_
  the panel, below it. Don't give one widget its own radius or fill.
- Bordered surfaces in the transcript (tables, fences, callouts, attachments)
  use `--ui-stroke-tertiary`. Not `border-border` — that's the app-wide
  default and reads too hot against the thread.
- Interactive directive chips in the composer expose their action on hover.
  The action stays visible for a 500ms grace period while the pointer crosses
  from the chip to the floating pill; leaving both dismisses it.
- A tool result may expose an inline action that opens a preview. It must not
  open the rail automatically.
- Tool rows reserve destructive red for explicit failures. Missing read paths and
  ambiguous exit-1 results use neutral notices, with details still available.
  Errors described inside returned data are not tool failures. Expanded failures
  show the actual explanation; supporting output keeps its normal text color.
- Nested transcript scrollers keep their height caps and hand vertical scrolling
  back to the thread at either edge (`overscroll-behavior-y: auto`), even when
  their content fits. Only the outer thread contains vertical overscroll;
  horizontal code/output boundaries may remain contained. Thinking previews
  follow new tokens only while near the bottom, preserving the user's reading
  position until they scroll back down.
- Composer status groups start collapsed except todos. Progress updates and queue
  pause/resume preserve the user's disclosure choice. Error banners meet the
  stack's top edge without a blank padding strip. File and preview links remain
  visible at the bottom of the stack, below the queue and all status groups.
  A centered ridge on the composer's top edge hides/reveals the entire stack,
  including the git row, with a short downward/upward drawer slide. Its choice
  persists per conversation and owner, not globally. Hidden sections stay
  mounted but inert so their disclosure choices survive; reduced motion is instant.
- Popping out a composer makes it the window's only visible composer. It keeps
  its viewport placement while hover or keyboard focus selects a chat pane;
  moving back into the editor retains that recipient. Drafts, attachments and
  queues stay session-owned. Docking restores the individual pane composers.
  In either placement, moving into a chat pane gives its editor typing focus
  immediately and preserves its caret. Layout-only hover events and delayed
  focus callbacks cannot replace that choice, and a live transcript selection
  is never cleared by focus-follow. Movement within the same pane
  must not flush React; deliberate Tab navigation and clicked controls still work.
  An inline message edit is a typing target of its own: opening one keeps focus
  in the edit editor, and neither its mount-time focus nor mouse movement while
  it is open hands the caret back to the pane composer.
  Active dictation or voice conversation pins the recipient until capture ends,
  keeping the microphone's stop controls and shortcut attached to its owner.
- Status-stack rows use `StatusRow` with a leading `dismiss` action, a state
  icon and optional trailing actions. `StatusDismissButton` owns the Codicon
  close button for previews, background tasks and queued prompts; do not swap
  it for a trash icon or a CSS glyph. Icons and controls align to the first text
  line, including messages with attachment metadata.
- `status-stack.css` owns the shared columns and `0.25rem` nesting step. Rows
  own their padding and full-width hover fill. `StatusControlRow` uses the same
  columns for goal/loop/heartbeat details; `StatusPendingIcon` supplies the
  dashed marker for tasks and criteria. The first row keeps its normal padding;
  the stack adds no extra top inset.
- Keep the rounded status card stationary, with the bounded scroll viewport
  inside it. The outer scroll boundary uses `overscroll-behavior-y: contain`;
  nested rosters and transcripts use `auto` so wheel input can hand off at an
  edge without trapping it or scrolling the chat behind the stack.
- Install, onboarding, connecting, boot failure, and reauthentication are
  distinct states with shared visual primitives. Preserve their recovery
  semantics when unifying appearance.
- Guide startup has a dedicated landing screen with the shared long-operation
  Loader and a localized startup label. It remains active until the guide's
  saved conversation is loaded. No greeting, composer, Skip setup, or statusbar
  appears early. Reduced motion uses a static BrandMark and the same label.
  On readiness, reveal the real conversation and fade controls in over 100ms.
  Never fabricate progress, delay readiness for motion, or replace a resumed
  conversation with a new greeting.
- Respect `AppShell` overlay ownership. Persistent terminal/content layers,
  route overlays, dialogs, and boot surfaces must not compete through ad-hoc
  z-index literals. Pick a rung of the ladder in `styles.css` instead —
  `--z-modal-backdrop` / `--z-modal` / `--z-modal-popover`, `--z-over-modal`
  (toasts, tooltips, command surfaces) and `--z-over-modal-content`,
  `--z-switcher-backdrop` / `--z-switcher`, then the boot chain
  `--z-connecting` → `--z-onboarding` → `--z-setup` → `--z-crash`. Plain
  `z-10`/`z-20` are still right for stacking _within_ one component.

## Iconography & brand

- **Tabler** is the default component/chrome set. Import its curated aliases and
  `iconSize` scale from `src/lib/icons.ts`; do not import icon packages directly
  in feature code.
- **`Codicon`** is the compact editor/tool/status vocabulary. Use
  `src/components/ui/codicon.tsx`, including `codiconIcon()` where a
  Tabler-shaped component is required.
- Pick the vocabulary by semantic context and reuse the existing icon for an
  action. Do not introduce a third icon set or mix styles within one control
  group.
- **`BrandMark`** (`src/components/brand-mark.tsx`) is the brand glyph — the
  chamfered geometric "B" monogram on a fixed tile, theme-aware: white mark on
  the `#0d1117` carbon tile in dark mode, black mark on white in light mode
  (keyed off `renderedMode` so bright surfaces in dark skins stay on the light
  mark). The marks are straight-line SVG paths in
  `assets/beam-mark-white.svg` / `assets/beam-mark-black.svg`, rendered by
  `scripts/generate_icons.py` onto the squircle backgrounds
  (`assets/backgrounds/`). It replaced scattered Sparkles glyphs in updates /
  onboarding / about. Use it for hero/brand moments; don't reintroduce
  decorative star/sparkle icons.

## Motion

- Visible windows keep animating when another app takes focus. Hidden/minimized
  windows and inactive panes may pause; background polling stays focus-gated.
- Animated integer counts reuse `AnimatedInt` in `src/components/ui/diff-count.tsx`.
  Its spring updates the DOM directly without per-frame React renders.
- Motion tokens live in `src/styles.css` (`:root`):
  - Durations: `--beam-dur-instant` (`80ms`), `--beam-dur-control` (`120ms`), `--beam-dur-panel` (`180ms`), `--beam-dur-choreography` (`240ms`).
  - Curves: `--beam-ease-enter` (`cubic-bezier(0.16, 1, 0.3, 1)`), `--beam-ease-exit` (`cubic-bezier(0.4, 0, 0.7, 0.2)`).
  - Reusable `@layer components` classes: `.beam-transition` (colour-only), `.beam-fade-in` (opacity), `.beam-slide-in` (panel/drawer opacity + translate), `.beam-scale-in` (dialog opacity + scale/translate). All collapse under the single `prefers-reduced-motion` gate at the top of `src/styles.css`.
- Quick, functional transitions (`--beam-dur-control` on controls, `--beam-dur-panel` on panels/dialogs). Respect `prefers-reduced-motion` for anything beyond a fade.
- Choreographed exits (e.g. onboarding's "matrix" fade-down) stagger per-element
  then settle the surface — the outer container's fade is _delayed_ so it
  doesn't swallow the inner animation. Don't let a global fade race the detail.
- Motion follows state; it never delays state. Selection, drag targets, cancel,
  and pressed feedback paint in the current frame.
- Do not animate layout geometry with `transition-all` on a hot interaction.
  Name the properties, avoid backdrop-filter repaints during movement, and
  remove animation before masking a performance problem.

## Direct manipulation & performance

The app should feel instant under real load — long transcripts, several panes,
live streams. Design toward that:

- Direct manipulation paints first; persistence reconciles after and rolls back
  visibly on failure.
- Keep interaction feedback cheap: hot-path state stays local or narrowly
  derived, not wired into heavy trees; pointer work coalesces per frame.
- One drop region has one visual owner, and drop targets speak one affordance
  language across files, sessions, tabs, and panes. Overlapping targets resolve
  to the active one instead of stacking overlays.
- Forgiving geometry beats pixel-perfect triggers; edge actions live near their
  edge, not clustered in the center.
- Expensive stateful surfaces stay mounted when hidden. Visibility is not
  lifecycle.

Prove speed with realistic content. A fast empty-state demo says nothing about a
long transcript or a busy terminal.

## Keyboard & cancellation

- Keyboard ownership follows focus. The focused surface wins its keys; shell
  shortcuts must not steal a terminal's or editor's bindings.
- Focusing the Sessions sidebar preserves the last active chat's visual emphasis.
  Dimming still distinguishes session panes; sidebar navigation must not desaturate
  the chat or transfer its active highlight to a hidden primary tab.
- Focused and hovered chat panes both retain full color and opacity. Only panes
  that are neither focused nor hovered recede, with 20% desaturation.
- Register global shortcuts through the shared layer, not ad-hoc listeners.
- One cancel gesture does one thing: cancel the active interaction, or close the
  topmost dismissable surface — never both, never the control underneath.
- Cancellation is synchronous in the UI even if cleanup is async: overlays,
  cursors, and pending gesture state clear at once.
- Flows that deliberately cannot be dismissed (install/onboarding, destructive
  confirmation) must make that explicit.

## i18n

- Every user-facing string goes through `useI18n()` (`src/i18n/context.tsx`).
  No literals in JSX.
- **Update all locales together** — every catalog registered in
  `src/i18n/catalog.ts`. A string change in `en.ts` that skips the others is a
  regression (drifted punctuation, stale labels). Keep trailing-punctuation and
  tone consistent across all of them. `fr`, `de`, and `es` are complete
  `Translations` objects, so a key missing there fails the type check; the
  `defineLocale()` overlays fall back to English instead.
- **Sparse locales** (`ar`, `ru`) override the English base through
  `defineLocale()`. Large catalogs are split by topic: the Arabic source lives
  in `src/i18n/ar_<topic>.ts`, recomposed by `src/i18n/ar.ts`.

## State (TypeScript)

The detailed state contract lives in the scoped
[`AGENTS.md`](./AGENTS.md). Visual code follows these essentials:

- Shared/cross-component state → small **nanostores**, not prop-drilling.
  Each feature owns its atoms; shared atoms live in `src/store`.
- Rendering components subscribe with `useStore`; non-render actions read with
  `$atom.get()`.
- Subscribe to derived coarse facts instead of high-frequency source atoms when
  the component does not render the full value.
- Colocated action modules over god hooks. A hook owns one narrow job.
- Keep persistence beside the atom that owns it. Route roots stay thin.
- Prefer `interface` for public props; extend React primitives
  (`React.ComponentProps<'button'>`, `Omit<…>`).

## Affordances

- `cursor-pointer` at the primitive level (Button, dropdown/select) — don't
  hardcode it per call site.
- Global focus-ring reset; titlebar actions have no active-background state.
- `Esc` closes every dismissable overlay/dialog (install/onboarding excluded);
  close is an x-icon, not the word "Close".

## Before you add something — checklist

- [ ] Reuse a primitive (`Button`, `SearchField`, `SegmentedControl`,
      `ListRow`, `Loader`, `ErrorState`, `LogView`, `ConfirmDialog`) instead of
      forking one?
- [ ] Tokens (`--ui-*`, `--beam-elevation-*`, `--beam-border-hairline`) - zero
      raw colors / one-off shadows?
- [ ] No `className` overriding a primitive's padding / size / radius / chrome?
- [ ] Tips only where hover teaches something new (no kebab / menu-trigger
      tips; unlabeled chrome that needs discovery gets `<Tip>` + `aria-label`)?
- [ ] No native `title=` on buttons?
- [ ] Keybind hints on tipped buttons use `useKeybindHint` / `TipKeybindLabel`?
- [ ] Overlay uses `--beam-elevation-popover` +
      `border-(--beam-border-hairline)`, no hard border?
- [ ] Flat — no card-in-card, no gratuitous row dividers?
- [ ] No automatic navigation, focus steal, or pane opening from background
      events?
- [ ] Direct manipulation paints immediately and rolls back cleanly on failure?
- [ ] Hot interactions avoid broad subscriptions, layout thrash, and
      `transition-all`?
- [ ] Keyboard ownership and single-action `Esc` behavior are correct?
- [ ] All registered locales updated for any new/changed string?
- [ ] `cursor-pointer`, focus ring, and `Esc`-to-close behave?
- [ ] Touched a primitive, token, or variant? Its named-contract entry in this
      file is updated in the same change.
