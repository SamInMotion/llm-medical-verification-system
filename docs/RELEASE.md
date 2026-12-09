# Releasing to the Hugging Face Space

Two remotes exist. `origin` is GitHub, which holds the source of record. `hf` is the Space at https://huggingface.co/spaces/TWhip/medtermcheck, which deploys whatever is pushed to its `main` branch.

The two histories diverged at commit `c374d94` and were joined on 2026-12-09 by a merge that kept the audited tree (`git merge -s ours hf/main`). Before that merge, the Space tree differed from GitHub `main` only in the README and one trailing newline in `ontology/icd_lookup.py`.

The README on GitHub has no Space frontmatter. The Space needs one, so the release branch `release/hf-2026-12` carries the frontmatter block and `license: mit` on top of the GitHub README.

## Steps

1. Make sure CI is green on `main` and the tests pass locally with `python -m pytest -q`.
2. Run `git fetch hf`, then `git checkout release/hf-2026-12` and `git merge main`.
3. Run `python scripts/prepare_hf_release.py --write`. It rebuilds the frontmatter from the one currently on `hf/main` and adds `license: mit` if it is missing.
4. Run the tests again and review `git diff --stat hf/main HEAD`, then commit.
5. Push with `git -c credential.helper= push hf release/hf-2026-12:main`. Hugging Face asks for a username and a write token as the password. Password login is not supported.
6. Wait for the build, then read `https://huggingface.co/api/spaces/TWhip/medtermcheck`. The `sha` must match the pushed commit and `runtime.stage` must read `RUNNING`.
7. Run one example in the Space with your own API key.

## Rollback

Revert the release commit on the release branch and push it the same way. Do not force-push the Space.

## State at the 2026-12 release

GitHub `main` at `e62e119`, tagged `audit-2026-12`. Space at `b66fbf4`. The Space reports "SNOMED-CT API: using fallback", so SNOMED checks there use the built-in 20-concept dictionary.
