#!/usr/bin/env bash
# Scan for text that must not go public.
#   tools/public_check.sh              scan every tracked file
#   tools/public_check.sh --diff BASE  scan only lines added since BASE (a git revision)
# Patterns are in tools/public_denylist.txt (extended regex, case-insensitive, # comments), plus a private list kept
# outside the repository for names that listing here would itself leak: $GENSTAGE_PRIVATE_DENYLIST, else
# ~/.config/generative-stage/private_denylist.txt; without it the scan refuses (exit 2) unless
# GENSTAGE_PUBLIC_CHECK_TRACKED_ONLY=1 says the tracked patterns alone are enough (a contributor without the list). The tracked list is not scanned.
# Prints file:line:text for each match and exits 1 if there is any.
set -euo pipefail

root="$(git rev-parse --show-toplevel)"
cd "$root"
deny="tools/public_denylist.txt"
[ -f "$deny" ] || { echo "public_check: missing $deny" >&2; exit 2; }

patterns="$(mktemp)"
trap 'rm -f "$patterns"' EXIT
private="${GENSTAGE_PRIVATE_DENYLIST:-$HOME/.config/generative-stage/private_denylist.txt}"
grep -vE '^[[:space:]]*(#|$)' "$deny" > "$patterns" || true
if [ -f "$private" ]; then grep -vE '^[[:space:]]*(#|$)' "$private" >> "$patterns" || true
elif [ "${GENSTAGE_PUBLIC_CHECK_TRACKED_ONLY:-}" = 1 ]; then echo "public_check: no private list at $private; tracked patterns only, as asked" >&2
else echo "public_check: no private list at $private: copy it from the maintainer's machine, or set GENSTAGE_PUBLIC_CHECK_TRACKED_ONLY=1 for the tracked patterns alone" >&2; exit 2; fi
[ -s "$patterns" ] || { echo "public_check: $deny has no patterns" >&2; exit 2; }

mode="tree"
base=""
case "${1:-}" in
  "") ;;
  --diff) mode="diff"; base="${2:?usage: public_check.sh --diff BASE}" ;;
  *) echo "usage: public_check.sh [--diff BASE]" >&2; exit 2 ;;
esac

if [ "$mode" = "tree" ]; then
  hits="$(git ls-files -z -- . ":!$deny" | xargs -0 grep -nIiE -f "$patterns" -- 2>/dev/null || true)"
else
  hits="$(git diff -U0 --no-color "$base" -- . ":!$deny" | awk '
    /^\+\+\+ b\// { file = substr($0, 7); next }
    /^@@/ { match($0, /\+[0-9]+/); line = substr($0, RSTART + 1, RLENGTH - 1) + 0; next }
    /^\+/ { print file ":" line ":" substr($0, 2); line++ }
  ' | grep -iE -f "$patterns" || true)"
fi

if [ -n "$hits" ]; then
  echo "$hits"
  echo "public_check: $(printf '%s\n' "$hits" | wc -l | tr -d ' ') match(es) against $deny" >&2
  exit 1
fi
echo "public_check: clean ($mode)"
