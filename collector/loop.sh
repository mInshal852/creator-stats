#!/usr/bin/env bash
# Collects new numbers every 15 minutes for about 5 hours, then ends so the next GitHub run can take over.
# (GitHub's own timer starts runs hours late, so one run stays on instead of starting 96 runs a day.)
EVERY=${EVERY:-900}        # seconds between updates
RUN_FOR=${RUN_FOR:-18000}  # seconds before handing over (GitHub stops a job after 6 hours)

save_tokens() {   # optional: keep Instagram tokens alive (needs the GH_PAT secret)
  if [ -f .new_tokens.json ] && [ -n "$GH_PAT" ]; then
    python -c "import json;[print(k+'='+v) for k,v in json.load(open('.new_tokens.json')).items()]" | while IFS='=' read -r k v; do
      GH_TOKEN="$GH_PAT" gh secret set "$k" --body "$v" --repo "$GITHUB_REPOSITORY" && echo "refreshed $k"
    done
  fi
  rm -f .new_tokens.json
}

update() {
  # always start from the newest version on GitHub, so edits you make there are respected
  git fetch -q origin main && git reset -q --hard origin/main || return 1
  timeout 720 python collector/collect.py || return 1
  python collector/build_dashboard.py || return 1
  git add data docs/data
  git diff --cached --quiet || git commit -qm "stats: $(date -u '+%F %H:%M') UTC" || return 1
  git push -q origin HEAD:main
}

main() {
  git config user.name "stats-bot"
  git config user.email "stats-bot@users.noreply.github.com"
  local start=$SECONDS next=$SECONDS good=0 wait
  while :; do
    echo "== update $(date -u '+%F %H:%M') UTC"
    if update; then good=$((good + 1)); [ "$good" = 1 ] && save_tokens; else echo "WARNING: this update failed, trying again next time"; fi
    export FULL_RUN=   # only the first update of a manual run refreshes everything
    next=$((next + EVERY))
    [ $((next - start)) -ge "$RUN_FOR" ] && break
    wait=$((next - SECONDS)); [ "$wait" -gt 0 ] && sleep "$wait"
  done
  echo "done: $good good update(s)"
  [ "$good" -gt 0 ]   # nothing worked: fail, so GitHub sends an email
}

main; exit
