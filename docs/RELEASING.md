# Releasing reelscribe

Releases are cut by pushing a tag. [`release.yml`](../.github/workflows/release.yml) then:

1. checks the tag (`v0.2.0`) matches `__version__`, both Claude plugin manifests and a `## [0.2.0]` CHANGELOG section;
2. reruns the full CI (lint, tests on every OS and Python version, package checks);
3. builds the wheel and sdist **once** and attests their build provenance;
4. publishes those files to PyPI with trusted publishing (OIDC, no API token);
5. creates the GitHub Release with the same files and the CHANGELOG section as notes.

If any step fails, nothing after it runs. A version that reached PyPI can't be re-uploaded; fix forward with a new patch version.

## One-time setup (repository owner)

1. **PyPI trusted publisher.** On pypi.org, under *Your projects → Publishing* (for a project that doesn't exist yet, use *Add a pending publisher*), add a GitHub publisher:
   - PyPI project name: `reelscribe`
   - Owner: `Muneeb912-cmd`, repository: `reelscribe`
   - Workflow: `release.yml`, environment: `pypi`
2. **GitHub environment.** In the repo's *Settings → Environments*, create `pypi`. Add yourself as a required reviewer so every PyPI upload waits for your click, and limit it to `v*` tags.
3. Optional: protect `main` so the CI checks must pass before merging.

## Cutting a release

```bash
git switch main && git pull
python scripts/bump_version.py 0.2.0      # version files + CHANGELOG heading
# edit CHANGELOG.md: make sure the new section lists the changes
python scripts/release_check.py --tag v0.2.0
git switch -c release/v0.2.0
git commit -am "chore(release): v0.2.0"
# open a PR, wait for CI, merge it, then tag the merge commit on main:
git switch main && git pull
git tag -a v0.2.0 -m "reelscribe v0.2.0"
git push origin v0.2.0
```

Watch the run under *Actions → Release*. Tags with `a`, `b` or `rc` (`v0.2.0rc1`) become GitHub pre-releases. PyPI still treats them as pre-releases, so `pip install reelscribe` skips them.

## Checking a release

```bash
pip install --upgrade reelscribe && reelscribe --version
gh attestation verify reelscribe-0.2.0-py3-none-any.whl --repo Muneeb912-cmd/reelscribe
```
