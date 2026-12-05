# Branch protection and release governance

Target workflow: scoped feature/maintenance branch → develop → main. Contributors may push their own branches and merge only approved, green PRs. Repository owner @Shasidharyadav must approve all contributor changes, including changes to CODEOWNERS and this policy. No direct pushes, force pushes, branch deletion or ordinary bypasses on protected branches.

## Required administrative setup

Code files do not activate branch protection. An administrator must configure active GitHub rulesets (Settings → Rules → Rulesets) for exact branches develop and main. Use separate rulesets so required checks can be configured independently. Enable:
- Require a pull request before merging; one approval and review from Code Owners.
- Dismiss stale approvals on new commits; require resolution of review conversations.
- Block force pushes and restrict deletions.
- Require status checks to pass, including branch-policy and the actual CI/security/native/release check contexts produced by that base branch. Select GitHub Actions as the expected source where offered; inspect the exact check names before adding them.
- No bypass actors for ordinary contributions, including administrator bypass. Do not restrict all updates, which would also prevent legitimate approved merges.
- Require an up-to-date branch on develop if CI capacity permits. On main, confirm the release PR originates from the actual upstream develop branch, not a similarly named fork.

The trusted-base branch-policy workflow has no token permissions, checks only event metadata, and never checks out or runs PR code. It accepts scoped feature/maintenance branches into develop, and only same-repository develop into main. Its check is mandatory only after a ruleset requires it.

## Bootstrap and owner-authored PRs

GitHub uses CODEOWNERS and pull_request_target workflows from the PR base branch. Before the files exist on each protected branch, owner-review and source-route enforcement through these files is not available there. Bootstrap this policy via an explicitly reviewed administrative change, then require the check once it is observed on that base. Main currently needs its first authorized develop-to-main release; do not release automatically just to install this policy. Until bootstrap is complete, the administrator must manually check the route and ensure approval.

GitHub does not allow PR authors to approve their own PRs. For a strict owner-only approval policy, a collaborator must author each PR (including release PRs), and the owner reviews it. If the owner needs to author PRs, a separately agreed review/bypass arrangement is necessary; do not silently bypass the rules.

Verify the active rulesets and test a disposable unapproved PR and an invalid-source PR before relying on enforcement. Do not try a direct push to production as a test. Keep evidence of the required check and review blocking merge.
