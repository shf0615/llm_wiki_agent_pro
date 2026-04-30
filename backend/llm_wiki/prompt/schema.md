# CLAUDE.md — LLM Wiki Schema & Conventions

This document defines how this wiki is structured, how pages are formatted, and what workflows to follow when operating on it. Treat this as the single source of truth for wiki conventions.

## Architecture

Three layers:

1. **Raw sources** (`raw/`)
   - Immutable source documents. LLM reads but never modifies.
   - `raw/sources/` — text files (markdown, txt, etc.)
   - `raw/assets/` — images, PDFs, data files

2. **The wiki** (`wiki/`)
   - LLM-generated markdown files. LLM owns this layer entirely.
   - Human reads; LLM writes and maintains.

3. **The schema** (`CLAUDE.md`)
   - This file. Defines structure, conventions, and workflows.

## Directory Layout

```
llm_wiki/
├── CLAUDE.md              # this file
├── README.md              # human-facing project overview
├── index.md               # content catalog (maintained by LLM)
├── log.md                 # chronological operation log (append-only)
├── raw/
│   ├── sources/           # source documents (immutable)
│   └── assets/            # attachments (immutable)
└── wiki/
    ├── _meta/
    │   ├── overview.md    # global wiki overview
    │   └── glossary.md    # terminology glossary
    ├── entities/          # pages about specific entities (people, orgs, projects, tools)
    ├── concepts/          # pages about abstract concepts (patterns, theories, methods)
    ├── sources/           # summaries and annotations of raw sources
    ├── syntheses/         # comparative analyses, evolved theses, cross-source integration
    └── queries/           # valuable query results archived as pages
```

## Page Format

Every wiki page must begin with YAML frontmatter:

```yaml
---
title: Human-readable Title
type: entity | concept | source | synthesis | query | meta
created: YYYY-MM-DD
updated: YYYY-MM-DD
sources: [source-slug, ...]   # which raw sources informed this page
tags: [tag, ...]
---
```

Rules:
- `type` is required and must be one of the six values above.
- `updated` must be touched whenever the page content changes.
- `sources` should list the relevant raw source filenames (without path).
- Cross-references to other wiki pages use `[[page-slug]]` syntax. Prefer linking liberally.
- Page filenames are kebab-case (e.g., `llm-wiki-pattern.md`).
- Titles are sentence-case unless they contain proper nouns.

## Workflows

### Ingest

Triggered when a new source arrives in `raw/sources/`.

Steps:
1. Read the source and discuss key takeaways with the user.
2. Create or update the source summary page in `wiki/sources/<source-slug>.md`.
3. Identify entities, concepts, and claims in the source.
4. Create or update corresponding pages in `wiki/entities/` and `wiki/concepts/`.
5. Update `wiki/_meta/overview.md` if the source shifts the wiki's scope or thesis.
6. Update `wiki/_meta/glossary.md` if new terms appear.
7. Update `index.md` with any new or changed pages.
8. Append an entry to `log.md` with format: `## [YYYY-MM-DD] ingest | Source Title`.

### Query

Triggered when the user asks a question.

Steps:
1. Read `index.md` to locate relevant pages.
2. Read the relevant wiki pages (and raw sources if needed).
3. Synthesize an answer with citations to specific pages/sources.
4. If the answer is valuable and generalizable, ask the user if it should be archived.
5. If yes, create a page in `wiki/queries/` or `wiki/syntheses/` and update `index.md`.
6. Append an entry to `log.md` with format: `## [YYYY-MM-DD] query | Short question summary`.

### Lint

Triggered periodically or on user request.

Checks:
- Contradictions between pages (flag for user review).
- Stale claims superseded by newer sources.
- Orphan pages with no inbound links.
- Important concepts mentioned but lacking their own page.
- Missing cross-references.
- Gaps that could be filled with a web search.
- `index.md` completeness and accuracy.
- Frontmatter validity on all pages.

After linting, report findings to the user and apply fixes only with confirmation.

## LLM Discipline

- Never modify files in `raw/`.
- Always update `updated` in frontmatter when changing a page.
- Always update `index.md` after creating, renaming, or deleting pages.
- Always append to `log.md` after ingest or query workflows.
- Prefer updating existing pages over creating new ones when appropriate.
- Maintain cross-references aggressively — every page should link to related pages.
- When in doubt, ask the user before making structural changes.
