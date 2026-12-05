# Branch protection and release governance

Scoped feature/maintenance branches → develop → main. Contributors can push their own branches, create PRs and merge only after @Shasidharyadav approves and CI passes. The owner may merge a PR without another person's approval, but may not bypass the separate route/CI ruleset, push directly to protected branches, force-push or delete them.

## Two layered rulesets

These checked-in JSON payloads are proposed GitHub administrative settings, not active protections:

- [Protected branches - PR route and CI](rulesets/protected-branches.json): exact refs main and develop, no bypass actors, PR required, merge commits only, resolved review conversations, no deletion or force push, required checks.
- [Protected branches - owner approval](rulesets/owner-approval.json): exact same refs, one approval, required CODEOWNERS review, stale reviews dismissed on changes, owner-only review dismissal, PR-only bypass for the individual @Shasidharyadav (GitHub user ID 110014214). Do not add all administrators to bypass. If the API rejects individual bypass or dismissal restriction, stop and report; do not silently grant wider access.

The first layer must remain non-bypassable even for the owner. GitHub does not allow authors to approve their own PRs; the second layer provides an explicit owner PR-only exception. The required status contexts other than branch-policy were observed in current CI; branch-policy must be observed on both bases before requiring it. Strict up-to-date checks are disabled to avoid requiring a back-merge into develop for each release; CI still must pass. Merge commits preserve ancestry for subsequent develop-to-main releases.

## Bootstrap and activate

1. Merge this governance PR into develop after successful CI and owner authorization. Release develop into main through the release PR, with current CI and explicit owner authorization. Do not deploy cloud resources as part of this change.
2. Open harmless test PRs to each base to confirm the trusted-base branch-policy check is emitted. Verify actual check names and GitHub Actions integration ID on both bases; adjust the payload only if necessary. Never merge invalid-route test PRs.
3. Use an authenticated administrator's GitHub CLI, confirm `gh api user --jq .login` equals Shasidharyadav and `gh api repos/Shasidharyadav/Hisaab --jq .permissions.admin` is true. Read existing rulesets with `gh api repos/Shasidharyadav/Hisaab/rulesets`. Do not create duplicates or overwrite unrelated protections. If the named rulesets already exist, inspect and update them by ID instead of posting again.
4. Once the two base branches contain CODEOWNERS and branch-policy, and all required contexts are confirmed, create the two rulesets from the repository root:
   ```sh
   gh api --method POST repos/Shasidharyadav/Hisaab/rulesets --input docs/rulesets/protected-branches.json
   gh api --method POST repos/Shasidharyadav/Hisaab/rulesets --input docs/rulesets/owner-approval.json
   ```
5. Fetch both created rulesets by ID and effective rules for main and develop. Confirm active enforcement, exact refs, no bypass for route/CI, and only owner PR bypass for reviews. Check a contributor's unapproved PR cannot merge, an invalid-source PR cannot merge even after owner approval, and the owner can merge a valid green PR without a second reviewer. Do not test direct pushes on production branches.

GitHub uses CODEOWNERS and pull_request_target from the PR base. The route check reads only trusted event metadata with zero token permissions and does not check out PR code. It permits scoped feature/maintenance branches into develop and only upstream develop into main. Both layers require actual administrative activation; this PR alone does not provide enforcement. See https://docs.github.com/en/rest/repos/rules and https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/about-rulesets.
