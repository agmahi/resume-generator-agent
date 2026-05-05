# Resume Style Guide

This is the single source of bullet/voice rules. Maintainer enforces these when writing or editing resume content; Tailor follows them when composing tailored output (Phase 2).

## Bullet structure

Every bullet follows the rule: **action verb + scope + measurable impact.**

- **Action verb (past tense for completed work, present for current):** Designed, Shipped, Led, Reduced, Migrated, Built, Scaled, Owned, Drove, Established.
- **Scope:** what the work covered — system, team size, traffic, dataset, budget. Quantify whenever possible.
- **Measurable impact:** the outcome. A number, a delta, a before/after, a saved cost, a customer-visible metric. If a number isn't available, name the externally-observable change ("unblocked launch of X", "eliminated quarterly toil for the on-call rotation").

**Good:**
> Designed and shipped pgvector-backed semantic search over 1.2M docs, replacing Elasticsearch and cutting p95 query latency 40% (220ms → 130ms).

**Bad:**
> Worked on search infrastructure improvements.

## Voice

- First person implicit (no "I", no "we" unless distinguishing your work from team work explicitly).
- Past tense for prior roles. Present tense for current role.
- No buzzwords ("synergy", "leverage X to drive Y", "thought leader").
- No vague verbs ("worked on", "helped with", "involved in"). Pick a specific action verb.
- No filler ("successfully", "effectively", "various"). The fact that you did it implies success; if you didn't succeed, that's a different bullet.

## Length

- One bullet per line, ideally one line on the rendered resume. Hard cap: two lines.
- A bullet that needs three lines is two bullets.

## Tags

Every bullet should carry inline `skill_tags` referencing entries in `skills.yaml`. Don't invent tags — if a relevant skill is missing, add it to `skills.yaml` first (Maintainer will prompt for confirmation).

## Project descriptions

Project files in `projects/` are 1–2 paragraphs. Lead with the problem, your specific role (not the team's), and the measurable outcome. Same voice rules apply.
