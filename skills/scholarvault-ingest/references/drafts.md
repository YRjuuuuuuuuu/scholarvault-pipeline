# Draft & Style Contracts (v2 + v1 Compatibility)

Always submit **body-only** UTF-8 Markdown to `scholarvault record`. The CLI validates evidence links and local `_assets/` image embeds, injects Obsidian YAML frontmatter, and snapshots baselines under `.scholarvault/baselines/`.

---

## 1. Modern v2 Mode (`flexible_headings: true`, Recommended)

Initialize with `scholarvault init --vault PATH --v2`.

### Unified Single-Paper Study Note (`Notes/<Topic>/<Year> - <ShortName> (<KEY>).md`)

One self-contained note replaces the legacy split between `Notes/` and `Reports/`. Organize naturally around the paper's logic rather than forcing rigid bureaucratic headings:

1. **Concise Bibliographic Header & Zotero Links**: Title, authors, venue/year, `[Zotero Item](zotero://select/library/items/<KEY>)`, `[PDF](zotero://open-pdf/library/items/<PDF_KEY>?page=1)`, and a 1–2 sentence core positioning statement.
2. **Problem Intuition & Back-of-the-Envelope Walkthrough**: Explain the concrete bottleneck the paper addresses; include a small numerical example when it clarifies the core tradeoff (explicitly labeled as a synthetic example).
3. **Core Mechanism, Pipeline & Equations**: State the algorithm's characteristics, innovations, and end-to-end pipeline first, then unpack equations with an explicit symbol legend immediately below each formula.
4. **Embedded Original Figures & Quantitative Evaluation**: Embed clean cropped diagrams/plots (`![[_assets/<KEY>/fig-....png]]`) directly alongside the prose that explains them, citing exact physical PDF pages via `[PDF p.N](zotero://open-pdf/library/items/<PDF_KEY>?page=N)`. Compare baselines objectively in a compact table.
5. **Deep Technical Questions & Hands-On Practice**: Close with 3–4 focused technical questions (with full physical/mathematical answers) plus a small reproducible experiment or code check when relevant — avoid mechanical flashcard/quiz checklists.

### Group-Meeting Presentation Deck (`Presentations/` or `组会/`)

- **Overview → Deep Dive → Synthesis** structure: start with system positioning, problem formulation, and a taxonomy of baseline vs. learning approaches; follow with a compact literature table and per-paper breakdowns (**Characteristics + Innovations + Pipeline → Core Details → Results & Limitations**).
- Embed cropped architecture diagrams and result plots cleanly without repetitive captions below every image.
- Use crisp, objective researcher prose — avoid rhetorical questions, lecturing tone, or exaggerated adjectives. Use academic direction arrows (`↑` / `↓`) in tables and charts.

### Automated v2 Validation Rules

`scholarvault record` enforces:
- Non-empty Markdown with at least one heading (`#`, `##`, or `###`).
- At least one in-range page citation matching `zotero://open-pdf/library/items/<PDF_KEY>?page=N` (or `[[Fulltext/<KEY>#Page N]]`).
- Every local `_assets/...` image embed (`![[_assets/...]]` or `![](_assets/...)`) must exist on disk inside the vault.

---

## 2. Legacy v1 Mode (`scholarvault init --vault PATH`)

Retained for backward compatibility when `flexible_headings` is disabled:

- **Note H2 headings (exact order)**: `Summary`, `Research question`, `Method`, `Evidence`, `Limitations` (with at least one `[[Fulltext/<KEY>#Page N]]` link in `Evidence`).
- **Report H2 headings (exact order)**: `Takeaways`, `Walkthrough`, `Next steps` (with at least one `[[Fulltext/<KEY>#Page N]]` link).
