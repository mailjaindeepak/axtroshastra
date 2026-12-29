#!/usr/bin/env bash
# Has this exact code already passed every CI suite?  Prints "true" or "false" (notes go to stderr).
#
#   already_tested.sh <owner/repo> <tree hash> [<commit sha to wait for>]
#
# ci.yml uploads a tiny artifact named ci-pass-<tree> once all suites pass. The tree hash is the hash of the
# files themselves, so a merge commit whose files equal what the PR tested has the same one.
# Results from forks are ignored: anyone can open a fork PR on this public repo and upload any artifact.
# With a commit sha (the deploy button), a push run still testing that commit is waited for, not repeated.
# Anything unexpected (API error, expired result, wait too long) answers "false": the tests simply run.
set -u
repo=$1 tree=$2 wait_sha=${3:-}
polls=${POLLS:-135} pause=${PAUSE:-20}          # 45 minutes, the longest suite's own limit

passed() {
  [ "$(gh api "repos/$repo/actions/artifacts?name=ci-pass-$tree&per_page=100" --jq \
    'any(.artifacts[]; (.expired | not) and .workflow_run.head_repository_id == .workflow_run.repository_id)' 2>/dev/null)" = true ]
}
running() {
  local n
  n=$(gh api "repos/$repo/actions/workflows/ci.yml/runs?head_sha=$wait_sha&event=push&per_page=100" --jq \
    '[.workflow_runs[] | select(.status != "completed")] | length' 2>/dev/null) || return 1
  [ "${n:-0}" -gt 0 ] 2>/dev/null
}

[[ $tree =~ ^[0-9a-f]{40}$ ]] || { echo "bad tree hash: '$tree'" >&2; echo false; exit 0; }
if passed; then echo true; exit 0; fi
if [ -n "$wait_sha" ]; then
  for ((i = 0; i < polls; i++)); do
    running || break
    echo "the push run is still testing this commit, waiting" >&2
    sleep "$pause"
  done
  if passed; then echo true; exit 0; fi
fi
echo false
