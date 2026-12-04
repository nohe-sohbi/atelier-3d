#!/usr/bin/env bash
# Fails when a commit changes an acceptance scenario, its harness, or what
# decides that they run, without being a lock commit.
#
# The scenarios (files named scenarios_*) and their harness (acceptance_*,
# which includes the workflow, for instance
# .github/workflows/acceptance_scenarios.yml, that runs them in CI) are the
# definition of done: a change that makes them pass by editing them proves
# nothing. The same goes for what runs them locally: a GNUmakefile or makefile
# next to the Makefile is locked outright, because make prefers both to the
# Makefile and one dropped there would replace `make scenarios`; and a commit
# that adds or removes a line mentioning the scenarios or the acceptance tests
# in the Makefile, in a package manifest (package.json, composer.json) or in
# any workflow is held to the same rule. Inside a Claude session a hook
# already refuses such an edit; this guard covers everyone else, people and
# agents alike.
#
# A lock commit says so in its message, with a trailer line:
#
#     Acceptance-Lock: 3 scenarios
#
# Copy it next to the scenarios (its name keeps it locked). Usage, from the
# repository root, with the path it was copied to, and, when the app lives in a
# folder of its own, that folder:
#
#     tests/acceptance/acceptance_guard.sh origin/main
#     listes/tests/acceptance/acceptance_guard.sh origin/main listes
#
# In CI it runs on every pull request. A project without CI runs it once
# before pushing. The base must be fetched (actions/checkout with
# fetch-depth: 0, or git fetch). Merge commits are skipped: what they bring was
# checked where it was written.
set -euo pipefail

base="${1:?usage: acceptance_guard.sh <base-ref> [app-folder]}"
# Paths are read from the repository's root, wherever the job runs from (a CI
# job that works in the app's folder would otherwise miss the root's workflows).
cd "$(git rev-parse --show-toplevel)"
app="${2:-.}"
app="${app#./}"
app="${app%/}"
# What runs the scenarios: at the root, and in the app's folder when it has one.
places=("")
if [ -n "$app" ] && [ "$app" != "." ]; then
  places+=("$app/")
fi
make_files=''
watched=()
for p in "${places[@]}"; do
  escaped="$(printf '%s' "$p" | sed 's/[][\.*^$+?(){}|]/\\&/g')"
  make_files="${make_files:+$make_files|}^${escaped}(GNUmakefile|makefile)\$"
  watched+=("${p}Makefile" "${p}package.json" "${p}composer.json")
done
watched+=(".github/workflows")
locked="(^|/)(scenarios|acceptance)_[^/]*\$|$make_files"
# Singular or plural, with or without the accent, any case, English or French:
# "make scenarios", "SCENARIO_REPORT", "Scénarios", "tests/acceptance/...",
# "tests d'acceptation".
mentions='sc(e|é)nario|acceptance|acceptation'
bad=0

for commit in $(git rev-list --no-merges "$base..HEAD"); do
  files="$(git diff-tree --no-commit-id --name-only -r "$commit" | grep -E "$locked" || true)"
  runs="$(git diff-tree --no-commit-id -p -r "$commit" -- "${watched[@]}" \
    | grep -E '^[+-]' | grep -vE '^(\+\+\+|---) (a/|b/|/dev/null)' | grep -iE "$mentions" || true)"
  [ -z "$files" ] && [ -z "$runs" ] && continue
  if git log -1 --format=%B "$commit" | git interpret-trailers --parse | grep -q '^Acceptance-Lock:'; then
    continue
  fi
  if [ "$bad" -eq 0 ]; then
    echo "Des tests d'acceptation, ou ce qui décide qu'ils tournent, ont été modifiés en"
    echo "dehors d'un commit de verrouillage. Ces fichiers définissent ce que fait l'app :"
    echo "un changement qui les retouche pour passer ne prouve rien. Ne fusionne pas cette"
    echo "PR en l'état."
    echo
  fi
  bad=1
  echo "Commit $(git log -1 --format='%h %s' "$commit") :"
  if [ -n "$files" ]; then
    printf '  %s\n' $files
  fi
  if [ -n "$runs" ]; then
    printf '%s\n' "$runs" | sed 's/^/  ligne /'
  fi
done

if [ "$bad" -eq 0 ]; then
  echo "Aucun test d'acceptation modifié hors verrouillage."
fi
exit "$bad"
