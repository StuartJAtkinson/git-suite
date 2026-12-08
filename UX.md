# UX conventions — git-suite

Reference for the SvelteKit UI in `ui/frontend/src/`. It records what the code
**actually does today**. Open design questions live in `CONSIDERATIONS.md`;
fixable drift lives in `ISSUES.md`.

Everything global is in `ui/frontend/src/app.css`. Route files carry only styles
local to that page — anything used by two or more pages is promoted into
`app.css` (`.tag`, `.bar`, `.badge`, `.repo-row`, `table`).

## Design tokens

One `:root` block at the bottom of `app.css`:

| Token | Value | Role |
|---|---|---|
| `--border` | `#e5e7eb` | every card / panel / section / row / table border |
| `--quiet-text` | `#9ca3af` | de-emphasised text: `.empty`, `.tag.none` |
| `--mono` | `'Consolas', 'Fira Code', monospace` | repo names, paths, commands, `.tag`, `.repo-chip`, `.preview-box` |
| `--brand` | `#0057b7` | links, default `<button>`, focus border |
| `--brand-hover` | `#003d8f` | button hover |
| `--brand-rgb` | `0,87,183` | RGB triple for the focus ring |
| `--info-bg` | `#e6effa` | the one light-blue background: `.p3`, active leaf |
| `--muted-text` | `#6b7280` | `.muted`, `.sub`, `.loading`, `button.secondary`, table headers |

Semantic colours stay literal in `app.css`: priority badges `.p1`–`.p4` (red /
orange / blue / grey), status chips `.tag.ok` / `.doc` / `.arch` / `.none`, and
`.repo-chip.alt` (commercial alternatives). The nav is the one dark surface
(`#1a1a2e`).

## Page skeleton

Every page: `.page-header` (`<h1>` + `.sub` one-liner), then content. A `.bar`
holds filters and controls; a `.section` with `.section-head` (`<h2>` left,
counts right) groups related rows; `.card` is a single white panel; `table` is
the dense list; `.preview-box` shows raw file text.

## Vocabulary

- **leaf** — a list a repo is filed under (the ledger's clump).
- **hub** — an owned repo that leads a domain; **satellite** — an owned repo
  folded into a hub; **keep** — an owned repo that stands alone.
- **unlisted** — on GitHub but in no leaf. **gone** — in a leaf but no longer on
  GitHub.
- **staged** — a `reference/` or `campaigns/` folder in a hub waiting to be absorbed.
