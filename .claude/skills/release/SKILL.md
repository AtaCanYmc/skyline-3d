---
name: release
description: Check and publish a new version of skyline-3d to PyPI, GitHub releases and the container registry. Use this in this repository when someone asks to prepare, test, publish or ship a version, to merge the Release Please pull request, or to find out why a release failed.
---

# Release a Version

Release Please keeps a pull request open with the next version and changelog. Merging it publishes everything. A version on PyPI can never be uploaded again, so all checks come before the merge.

**Merging is the maintainer's decision.** "Prepare a release" covers steps 1 and 2 only. Continue with step 3 when the maintainer has clearly asked to publish this version.

## 1. Is there something to release?

```bash
gh pr list --label "autorelease: pending"
git fetch origin --tags
git log --oneline "$(git describe --tags --abbrev=0 origin/main)"..origin/main
```

Documentation and tests alone do not need a version. The website already follows `main`, so do release when it describes an option that the published package does not have.

Merge or postpone open pull requests first, because each merge changes the release pull request.

## 2. Test the exact commit

The release pull request does not run CI by itself. `GITHUB_TOKEN` does not start other workflows. Test its head commit in a separate worktree, so that open work is not disturbed:

- The CI of `main` is green, and the release branch is based on the current `main`.
- The diff contains only the version, the changelog and the manifest.
- The changelog reads well for users.
- `make ci` and `make dist-check` pass.

Note the commit that you tested.

## 3. Publish

Merge with a squash, and pass the tested commit to `--match-head-commit`. The merge then fails if the pull request changed in the meantime. The workflow `release-please.yml` creates the tag, publishes to PyPI and pushes the container image.

If a job fails, fix the cause and re-run the failed jobs of that run. Do not rename the workflow file or the `pypi` environment, because PyPI trusts exactly these names.

## 4. Verify what users get

- Install the version from PyPI in a new environment, build a small model and run `inspect`. The index can lag by a few minutes.
- The GitHub release and its tag exist.
- `ghcr.io/atacanymc/skyline-3d` has the version and `latest`, for `amd64` and `arm64`.
- The CI of `main` is green after the merge.

Report what was checked and what was not.
