#!/bin/bash
# Writes the notes every half hour until shortly after the market has closed. A fault in one round never ends the others.
round() {
  mkdir -p /tmp/results
  if [ -n "$(git ls-remote --heads origin results)" ]; then
    git fetch -q --depth 1 origin results || return 1
    for f in journal.db test.json; do git show "FETCH_HEAD:$f" > "/tmp/results/$f" || rm -f "/tmp/results/$f"; done
  fi
  .venv/bin/watch --results /tmp/results --out out || return 1
  cd out || return 1
  git checkout -q --orphan "new$1" && git add -A && git commit -qm "Notes $(TZ=Asia/Kolkata date '+%d %b %H:%M')" && git push -q -f origin "new$1:watch"
}
n=0 good=0
while [ $SECONDS -lt "${1:-19000}" ]; do
  n=$((n + 1)); began=$SECONDS
  if (round $n); then good=$((good + 1)); else echo "Round $n did not work."; (cd out && git reset -q --hard && git clean -qfd) || true; fi
  [ "$(TZ=Asia/Kolkata date +%H%M)" -lt 1640 ] || break
  rest=$((1800 - SECONDS + began)); [ $((SECONDS + rest)) -lt "${1:-19000}" ] || break
  sleep $((rest > 60 ? rest : 60))
done
echo "$good of $n rounds worked."
cat out/README.md >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
[ "$(TZ=Asia/Kolkata date +%H%M)" -lt 1640 ] && echo "again=yes" >> "${GITHUB_OUTPUT:-/dev/null}"
[ $good -gt 0 ]
