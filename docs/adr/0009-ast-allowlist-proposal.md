# ADR 0009 (proposal, not implemented): AST node-type allowlist for SQL guard

- Status: Proposed, not implemented
- Date: 2026-12-18
- Deciders: Nader Walid
- Scope: design proposal for `app/sql_guard.py`; no guard behavior changed.

## Idea

Instead of only blocking a denylist of node types, keep a **node-type allowlist**:
parse the SQL, walk the AST, and reject any node type not explicitly allowed
with `SYNTAX_NOT_ALLOWED`. The intent is fail-closed for syntax the guard has
never seen, including new sqlglot node types.

This is not a replacement for semantic checks: relation allowlist, function
allowlist, limits, casts, recursive CTE, `TABLESAMPLE`, and niladic keywords
still matter. A node-type allowlist alone is not a sandbox.

## Evidence from the current corpora

- 40 valid queries: **60 distinct node types**.
- 34 reviewer probes: **43 distinct node types**.
- 24 probe types are not in the 40-valid set; 42 valid types are not in the 34
  probes.
- A naive allowlist built from the 40 valid types would **reject 2 currently
  allowed probes** (`R22`, `R28`) and would **allow 5 currently blocked probes**
  if used alone (`R14`, `R17`, `R19`, `R23`, `L03`).

So a type allowlist catches unknown syntax, but it is both over-broad (safe
dollar-quoting / `ANY` + literal `ARRAY` / `ILIKE` / `Paren` combinations) and
under-broad (relation, subquery, homoglyph, quoted-identifier, and limit rules
must stay). It should be an additional pre-filter, not the only check.

## Maintenance cost when sqlglot is upgraded

- New/renamed AST node types can appear; the allowlist must be reviewed and
  extended deliberately, or valid new syntax will fail closed.
- Parser upgrades can change how a construct is represented (for example
  `FETCH`/`OFFSET`/`ANY`/`ARRAY`); tests and corpus expectations must be
  re-checked.
- Keep the sqlglot version pinned; run corpus + reviewer probes + a small
  differential/fuzz suite on every upgrade.
- Expect false positives to require context rules, and false negatives to require
  the existing semantic checks; do not treat "type is allowed" as "query is safe".

## Decision needed

Adopt as an additional pre-filter after the current guard passes the 98/54
corpora and reviewer probes, or keep the current deny-by-default AST checks for
PR #12? Recommendation: do not replace the current guard; revisit only with a
separate PR and a version-pinned experiment.
