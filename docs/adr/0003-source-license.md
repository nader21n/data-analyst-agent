# ADR 0003: Source license and repository visibility

- Status: Accepted
- Date: 2026-12-14
- Deciders: Nader Walid

## Context

The repository is public for portfolio evaluation. Nader wants nobody else to be able to use the code, so MIT is not acceptable. The MIT LICENSE (commit 3314454, replaced by 94eec42) is replaced with a proprietary "All rights reserved" notice. The project uses third-party data (World Bank WDI, CC BY 4.0) and third-party dependencies, which remain under their own licenses.

A public GitHub repository can still be viewed and forked on GitHub under GitHub's terms. The license is a legal barrier, not a technical one: it cannot prevent someone from viewing a public repo or from using GitHub's features. Legal points are UNVERIFIED; this ADR is not legal advice.

## Decision

1. Replace the MIT LICENSE with the following proprietary notice (exact text):

> Copyright (c) 2026 Nader Walid. All rights reserved.
>
> This source code is publicly visible for portfolio evaluation only. No permission is granted to copy, modify, distribute, sublicense or use this software, in whole or in part, without prior written permission from the copyright holder.
>
> Third-party data (World Bank WDI, CC BY 4.0) and third-party dependencies remain under their own licenses.

2. Add this ADR.
3. Keep the repository public.
4. Treat the license as a legal/licensing barrier, not an access control. Public viewing/forking under GitHub's terms remains possible.
5. Update the README license section to match this notice and add the World Bank WDI attribution (Step 12).

## Consequences

- The code is publicly visible, but the project claims all rights reserved except the limited portfolio-evaluation view stated in the notice.
- MIT/BSD/Apache-style permissive licensing is avoided.
- Third-party WDI data and dependencies still require their own attribution/license compliance.
- A public repo can be viewed/forked under GitHub's terms; the license does not technically prevent that.
- Legal review is needed before relying on this notice for enforcement or commercial decisions.
- The README and ADR must stay in sync with the LICENSE.

## Alternatives considered

- MIT/Apache/BSD: too permissive; contradicts the goal of preventing others from using the code.
- Private repository: would reduce public portfolio visibility; not desired.
- No license file: default all-rights-reserved, but an explicit notice is clearer and better for portfolio/legal communication.

## Legal points UNVERIFIED

- Whether the notice is enforceable as written; whether "portfolio evaluation only" is sufficiently clear.
- GitHub Terms of Service and fork behavior for public repositories.
- CC BY 4.0 attribution/redistribution requirements for WDI and any third-party indicators.
- Third-party dependency licenses and notices.
- This ADR is not legal advice; consult a qualified lawyer.
