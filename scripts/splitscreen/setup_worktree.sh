#!/usr/bin/env bash
# Makes a fresh worktree of this fork ready to work and test in. Orca runs it for every new workspace
# (orca.yaml); run it by hand in a worktree made with `git worktree add`. Safe to run again.
# Sets this clone's git identity and upstream remote, checks the build tools, and copies the test
# binaries and game data (gitignored) from the ready-made set named in HANDOFF.md. It builds nothing.
# Exit code 1: the worktree can't run the game yet. Written with AI assistance (AI-assisted).
set -uo pipefail
cd "$(dirname "$0")/../.." || exit 1

git config user.name Claude
git config user.email noreply@anthropic.com
git remote get-url upstream >/dev/null 2>&1 ||
	git remote add upstream https://github.com/open-goal/jak-project.git
git remote set-url --push upstream DISABLED

tip="$HOME/dev-scratch/jak-project/tip"
copy="$HOME/Documents/jak-coop-tools/coop-test-mcp/demo/worktree-setup.sh"

for t in cmake ninja clang python3; do
	command -v "$t" >/dev/null || echo "setup: $t is missing (needed to build)" >&2
done

ready=0
if [[ ! -x "$copy" ]]; then
	echo "setup: NOT READY for game tests: no test tools at $copy" >&2
elif ! "$copy" "$PWD"; then
	echo "setup: NOT READY for game tests: binaries or game data missing in $tip (see HANDOFF.md)" >&2
else
	ready=1
	# the copied binaries only fit a branch with the same C++ code
	if ! git diff --quiet "$(cat "$tip/build/COMMIT" 2>/dev/null)" HEAD -- \
		CMakeLists.txt common decompiler game goalc test third-party 2>/dev/null; then
		echo "setup: this branch's C++ differs from the copied binaries: build it before testing" >&2
	fi
fi

echo "setup: branch $(git branch --show-current), commits as $(git config user.name) <$(git config user.email)>"
echo "setup: read HANDOFF.md first, then the fork section of AGENTS.md"
((ready))
