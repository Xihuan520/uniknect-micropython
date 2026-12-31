#!/usr/bin/env bash
# Idempotent full mirror for quectel-develop/uniknect-micropython.
# It only adds/updates generated files and does not delete Git refs, releases,
# release assets, local archives, metadata, or historical run directories.
set -uo pipefail
export GIT_TERMINAL_PROMPT=0
export PYTHONUNBUFFERED=1

UP_OWNER="quectel-develop"
UP_REPO="uniknect-micropython"
UP="${UP_OWNER}/${UP_REPO}"
TGT_OWNER="Xihuan520"
TGT="${TGT_OWNER}/${UP_REPO}"
UP_URL="https://github.com/${UP}.git"
UP_WIKI_URL="https://github.com/${UP}.wiki.git"
TGT_URL="https://github.com/${TGT}.git"
ROOT="/home/user/uniknect-micropython-mirror-20270101"
RUN_ID="${1:-$(TZ=Asia/Shanghai date +%Y%m%d-%H%M%S)}"
SCRIPT_DIR="${ROOT}/scripts"
BARE="${ROOT}/bare"
WORK="${ROOT}/work-${RUN_ID}"
META="${ROOT}/metadata"
ARCHIVE_ROOT="${ROOT}/archive"
ARCHIVE="${ARCHIVE_ROOT}/${RUN_ID}"
LOG_DIR="${ROOT}/logs"
VERIFY_ROOT="${ROOT}/verify"
DELIVER="/home/user/Doubao/chats/38463132030421506/uniknect-micropython-mirror"
LOG="${LOG_DIR}/${RUN_ID}.log"

mkdir -p "$ROOT" "$SCRIPT_DIR" "$META" "$ARCHIVE" "$LOG_DIR" "$VERIFY_ROOT" "$DELIVER"
exec > >(tee -a "$LOG") 2>&1
exec 9>"${ROOT}/.run.lock"
if command -v flock >/dev/null 2>&1; then flock -n 9 || { echo "another run is active"; exit 3; }; fi

FAILURES=()
WARNINGS=()
START_TS="$(date +%s)"
log() { echo "[uniknect $(date -u +%H:%M:%SZ)] $*"; }
stage() { echo; echo "==================== $* ===================="; }
mark_warn() { WARNINGS+=("$1"); log "WARN $1"; }
mark_fail() { FAILURES+=("$1"); log "ERROR $1"; }

run_optional() {
  local name="$1"; shift
  if "$@"; then log "OK $name"; else mark_warn "$name rc=$?"; fi
}

cp -f /home/user/mirror-batch-20270101/bin/mirror_archive.py "$SCRIPT_DIR/mirror_archive.py" 2>/dev/null || true
chmod +x "$SCRIPT_DIR"/*.py 2>/dev/null || true

log "RUN_ID=${RUN_ID} upstream=${UP} target=${TGT}"
gh auth setup-git >/dev/null 2>&1 || true

stage "ensure target repository"
DEFAULT_BRANCH="$(gh api "repos/${UP}" --jq '.default_branch // "master"' 2>/dev/null || echo master)"
if gh repo view "$TGT" >/dev/null 2>&1; then
  log "target already exists: ${TGT}"
else
  created=0
  for attempt in 1 2 3 4 5 6; do
    log "creating public target attempt ${attempt}"
    if gh repo create "$TGT" --public \
      --description "Full offline mirror/archive of ${UP}: Git history/tags, releases and firmware assets, LFS objects, docs, issues/PR metadata and checksums." \
      2>&1 | tail -5; then
      if gh repo view "$TGT" >/dev/null 2>&1; then created=1; break; fi
    fi
    sleep $((30 * attempt))
  done
  [ "$created" = 1 ] || { mark_fail "target-create"; exit 4; }
fi
gh api -X PATCH "repos/${TGT}" \
  -f description="Full offline mirror/archive of ${UP}: Git history/tags, releases and firmware assets, LFS objects, docs, issues/PR metadata and checksums." \
  -f homepage="https://github.com/${UP}" >/dev/null 2>&1 || mark_warn "target-description"
TOPICS_JSON="$(gh api "repos/${UP}" --jq '[.topics[]?]' 2>/dev/null || echo '[]')"
if [ "$TOPICS_JSON" != "[]" ] && [ -n "$TOPICS_JSON" ]; then
  python3 - "$TGT" "$TOPICS_JSON" <<'PY' || mark_warn topics
import json, subprocess, sys
repo, topics = sys.argv[1], json.loads(sys.argv[2])
subprocess.run(["gh","api","-X","PUT",f"repos/{repo}/topics","--input","-"],
               input=json.dumps({"names": topics}), text=True, check=False)
PY
fi

stage "clone/fetch all Git references"
if [ -d "${BARE}/objects" ] && [ -f "${BARE}/HEAD" ]; then
  git --git-dir="$BARE" remote remove origin 2>/dev/null || true
  git --git-dir="$BARE" remote add origin "$UP_URL"
  git --git-dir="$BARE" fetch origin \
    '+refs/heads/*:refs/heads/*' '+refs/tags/*:refs/tags/*' 2>&1 | tail -4 || mark_warn "bare-fetch"
else
  [ -e "$BARE" ] || { git clone --mirror "$UP_URL" "$BARE" 2>&1 | tail -4 || mark_fail "bare-clone"; }
  if [ ! -d "${BARE}/objects" ]; then git init --bare "$BARE"; fi
  git --git-dir="$BARE" remote remove origin 2>/dev/null || true
  git --git-dir="$BARE" remote add origin "$UP_URL"
  git --git-dir="$BARE" fetch origin \
    '+refs/heads/*:refs/heads/*' '+refs/tags/*:refs/tags/*' 2>&1 | tail -4 || mark_warn "bare-fetch"
fi
if git ls-remote origin 'refs/pull/*/head' 2>/dev/null | grep -q .; then
  git --git-dir="$BARE" fetch origin \
    '+refs/pull/*/head:refs/pull/*/head' '+refs/pull/*/merge:refs/pull/*/merge' 2>&1 | tail -3 || true
fi
git --git-dir="$BARE" remote remove target 2>/dev/null || true
git --git-dir="$BARE" remote add target "$TGT_URL"

stage "push upstream branches and tags without force"
while IFS=$'\t' read -r sha ref; do
  [ -n "${sha:-}" ] || continue
  case "$ref" in refs/heads/*|refs/tags/*)
    if git --git-dir="$BARE" push target "${ref}:${ref}" 2>&1 | grep -Ei 'error|reject|failed|non-fast' | head -4; then
      mark_warn "push-${ref}"
    fi ;;
  esac
done < <(git --git-dir="$BARE" for-each-ref --format='%(objectname)%09%(refname)' refs/heads refs/tags)
gh api -X PATCH "repos/${TGT}" -f default_branch="$DEFAULT_BRANCH" >/dev/null 2>&1 || mark_warn default-branch

stage "prepare immutable run worktree"
if [ -d "${WORK}/.git" ]; then
  git -C "$WORK" remote remove origin 2>/dev/null || true
  git -C "$WORK" remote add origin "$UP_URL"
  git -C "$WORK" fetch origin '+refs/heads/*:refs/heads/*' '+refs/tags/*:refs/tags/*' 2>&1 | tail -3 || mark_warn work-fetch
else
  git clone "$UP_URL" "$WORK" 2>&1 | tail -4 || mark_fail "work-clone"
fi
git -C "$WORK" checkout "$DEFAULT_BRANCH" 2>&1 | tail -2 || mark_warn checkout
git -C "$WORK" merge --ff-only "origin/${DEFAULT_BRANCH}" 2>&1 | tail -2 || mark_warn ff-merge

stage "restore Git LFS attachments"
python3 "$SCRIPT_DIR/restore_lfs.py" --work "$WORK" --meta "$META" \
  --upstream "$UP" --branch "$DEFAULT_BRANCH" || mark_warn lfs-restore

stage "wiki"
WIKI_ARG=""
WIKI_STATUS="not-run"
if [ -d "${ROOT}/wiki/.git" ]; then
  if git -C "${ROOT}/wiki" fetch origin '+refs/heads/*:refs/heads/*' 2>"$META/wiki-error.log"; then
    WIKI="${ROOT}/wiki"; WIKI_STATUS="ok"
  else WIKI_STATUS="fetch-failed"; fi
else
  WIKI="${ROOT}/wiki-${RUN_ID}"
  if git clone "$UP_WIKI_URL" "$WIKI" >"$META/wiki-clone.log" 2>&1; then
    if [ -n "$(git -C "$WIKI" ls-files 2>/dev/null)" ]; then WIKI_STATUS="ok"; else WIKI_STATUS="empty"; fi
  else
    WIKI_STATUS="absent-or-disabled"; WIKI=""
  fi
fi
mkdir -p "$META/wiki-pages"
if [ -n "${WIKI:-}" ] && [ -d "$WIKI" ]; then
  tar --exclude='.git' -cf - -C "$WIKI" . 2>/dev/null | tar -xf - -C "$META/wiki-pages" 2>/dev/null || true
  WIKI_ARG="$WIKI"
fi
echo "$WIKI_STATUS" > "$META/wiki-status.txt"
log "wiki=${WIKI_STATUS}"

stage "collect GitHub metadata"
run_optional metadata python3 "$SCRIPT_DIR/mirror_archive.py" collect \
  --up "$UP" --repo "$UP_REPO" --dir "$ROOT"

stage "download GitHub-hosted links and attachments"
run_optional github-attachments python3 "$SCRIPT_DIR/mirror_archive.py" attachments \
  --dir "$ROOT" --source "$WORK" --wiki "$WIKI_ARG" --target "$TGT" --workers 6

stage "download direct external files"
run_optional external-files python3 "$SCRIPT_DIR/download_external_direct_files.py" --root "$ROOT"

stage "sync upstream releases and every asset"
run_optional release-sync python3 "$SCRIPT_DIR/sync_upstream_releases.py" \
  --root "$ROOT" --upstream "$UP" --target "$TGT"

stage "source file manifest and Git refs"
SOURCE_STAGE="${ROOT}/source-stage-${RUN_ID}"
mkdir -p "$SOURCE_STAGE"
tar -C "$WORK" --exclude='./.git' -cf - . | tar -C "$SOURCE_STAGE" -xf -
# Materialized LFS objects are copied over their pointer files in the staging tree.
if command -v rsync >/dev/null 2>&1; then
  rsync -a --exclude='*.json' "$META/lfs-objects/" "$SOURCE_STAGE/" 2>/dev/null || true
else
  ( cd "$META/lfs-objects" && find . -type f ! -name '*.json' -print0 | \
      while IFS= read -r -d '' f; do mkdir -p "$SOURCE_STAGE/$(dirname "$f")"; cp -f "$f" "$SOURCE_STAGE/$f"; done )
fi
( cd "$SOURCE_STAGE" && find . -path ./.git -prune -o -type f -print0 | sort -z | xargs -0 sha256sum ) \
  > "$META/source-tree-sha256.txt"
git --git-dir="$BARE" for-each-ref --format='%(objectname)%09%(refname)' | sort > "$META/local-refs.txt"
git ls-remote "$TGT_URL" 2>/dev/null | sort > "$META/remote-refs-before-metadata.txt"
cp -f "$META/remote-refs-before-metadata.txt" "$META/remote-refs.txt"

SHA="$(git --git-dir="$BARE" rev-parse "refs/heads/${DEFAULT_BRANCH}" 2>/dev/null || true)"
[ -n "$SHA" ] || SHA="$(git -C "$WORK" rev-parse HEAD)"
BUNDLE="${ARCHIVE}/${UP_REPO}-all-refs-${RUN_ID}.bundle"
SOURCE_TGZ="${ARCHIVE}/${UP_REPO}-source-${RUN_ID}.tar.gz"
META_TGZ="${ARCHIVE}/${UP_REPO}-mirror-metadata-${RUN_ID}.tar.gz"

mapfile -t PULL_REFS < <(git --git-dir="$BARE" for-each-ref --format='%(refname)' refs/pull 2>/dev/null)
git --git-dir="$BARE" bundle create "$BUNDLE" --branches --tags "${PULL_REFS[@]}" 2>&1 | tail -2 \
  || mark_fail bundle
tar -C "$SOURCE_STAGE" --exclude='./.git' -czf "$SOURCE_TGZ" . || mark_fail source-tar

python3 "$SCRIPT_DIR/mirror_archive.py" report \
  --dir "$ROOT" --run-id "$RUN_ID" --up "$UP" --target "$TGT" --repo "$UP_REPO" \
  --bare "$BARE" --archive "$ARCHIVE" || mark_warn initial-report

mkdir -p "$META"
tar -czf "$META_TGZ" -C "$ROOT" metadata scripts MIRROR.md 2>/dev/null || mark_fail metadata-tar

( cd "$ARCHIVE" && find . -maxdepth 1 -type f \
    \( -name '*.bundle' -o -name '*.tar.gz' -o -name 'RELEASE-NOTES.md' -o -name 'MIRROR.md' \) -print0 \
  | sort -z | xargs -0 sha256sum > SHA256SUMS.txt )

stage "create/update archive release ${RUN_ID}"
TAG="archive-${RUN_ID}"
RELEASE_FILES=()
for f in "$BUNDLE" "$SOURCE_TGZ" "$META_TGZ" "$ARCHIVE/RELEASE-NOTES.md" "$ARCHIVE/MIRROR.md" "$ARCHIVE/SHA256SUMS.txt"; do
  [ -s "$f" ] && RELEASE_FILES+=("$f")
done
if gh release view "$TAG" --repo "$TGT" >/dev/null 2>&1; then
  gh release upload "$TAG" "${RELEASE_FILES[@]}" --repo "$TGT" --clobber 2>&1 | tail -3 || mark_warn archive-upload
else
  gh release create "$TAG" "${RELEASE_FILES[@]}" --repo "$TGT" --target "$SHA" \
    --title "${UP_REPO} full mirror archive ${RUN_ID}" \
    --notes-file "$ARCHIVE/RELEASE-NOTES.md" 2>&1 | tail -3 || mark_fail archive-create
fi
gh api "repos/${TGT}/releases/tags/${TAG}" > "$META/archive-release.json" 2>/dev/null || true
RELEASE_URL="$(python3 -c 'import json,sys; p="'$META'/archive-release.json"; d=json.load(open(p)); print(d.get("html_url",""))' 2>/dev/null || true)"

stage "commit metadata to mirror/archive and default branch"
git -C "$WORK" remote remove target 2>/dev/null || true
git -C "$WORK" remote add target "$TGT_URL"
git -C "$WORK" fetch target '+refs/heads/*:refs/remotes/target/*' 2>&1 | tail -2 || true
mkdir -p "$WORK/mirror/scripts" "$WORK/mirror/wiki"
# Metadata binaries stay in release archives; Git stores JSON, manifests and LFS verification.
tar -C "$META" \
  --exclude='attachments/files' \
  --exclude='lfs-objects/*.zip' \
  --exclude='lfs-objects/*.part' \
  -cf - . | tar -C "$WORK/mirror" -xf - 2>/dev/null || mark_warn metadata-copy
cp -f "$SCRIPT_DIR"/*.py "$WORK/mirror/scripts/" 2>/dev/null || true
cp -f "$0" "$WORK/mirror/scripts/run-uniknect-mirror.sh" 2>/dev/null || true
if [ -n "${WIKI_ARG:-}" ] && [ -d "$WIKI_ARG" ]; then
  tar --exclude='.git' -cf - -C "$WIKI_ARG" . | tar -C "$WORK/mirror/wiki" -xf - 2>/dev/null || true
fi
cp -f "$ROOT/MIRROR.md" "$WORK/MIRROR.md" 2>/dev/null || true

if git -C "$WORK" show-ref --verify --quiet refs/heads/mirror/archive; then
  git -C "$WORK" checkout mirror/archive 2>&1 | tail -2
  if git -C "$WORK" rev-parse --verify target/mirror/archive >/dev/null 2>&1; then
    git -C "$WORK" merge --no-edit target/mirror/archive 2>&1 | tail -2 || {
      git -C "$WORK" merge --abort 2>/dev/null || true; mark_warn mirror-merge; }
  fi
else
  git -C "$WORK" checkout -b mirror/archive "$DEFAULT_BRANCH" 2>&1 | tail -2
fi
git -C "$WORK" add mirror MIRROR.md 2>/dev/null || true
if git -C "$WORK" diff --cached --quiet; then
  log "no initial metadata Git changes"
else
  git -C "$WORK" -c user.name=Xihuan520 -c user.email=624015796@qq.com \
    commit -m "chore(mirror): archive ${UP} metadata and attachments (${RUN_ID})" 2>&1 | tail -3 || mark_warn mirror-commit
fi
git -C "$WORK" push target mirror/archive 2>&1 | tail -3 || mark_warn mirror-push

git -C "$WORK" checkout "$DEFAULT_BRANCH" 2>&1 | tail -1 || true
if git -C "$WORK" rev-parse --verify "target/${DEFAULT_BRANCH}" >/dev/null 2>&1; then
  git -C "$WORK" merge --no-edit "target/${DEFAULT_BRANCH}" 2>&1 | tail -2 || {
    git -C "$WORK" merge --abort 2>/dev/null || true; mark_warn default-merge; }
fi
if git -C "$WORK" merge --ff-only mirror/archive 2>&1 | tail -2; then :; else
  git -C "$WORK" merge --no-edit mirror/archive 2>&1 | tail -3 || mark_warn default-merge-commit
fi
git -C "$WORK" push target "$DEFAULT_BRANCH" 2>&1 | tail -3 || mark_warn default-push
# The metadata branch is a fast-forward descendant of the default branch.
# Push by refspec even if a dirty LFS worktree prevented a local checkout.
git -C "$WORK" push target "$DEFAULT_BRANCH:refs/heads/mirror/archive" 2>&1 | tail -3 || mark_warn mirror-push-final
git --git-dir="$BARE" fetch target '+refs/heads/*:refs/remotes/target/*' 2>&1 | tail -2 || true
git ls-remote "$TGT_URL" 2>/dev/null | sort > "$META/remote-refs.txt"

stage "final report and verification metadata"
python3 "$SCRIPT_DIR/build_final_report.py" \
  --root "$ROOT" --run-id "$RUN_ID" --upstream "$UP" --target "$TGT" \
  --branch "$DEFAULT_BRANCH" --sha "$SHA" --release-url "$RELEASE_URL" || mark_warn final-report
cp -f "$ROOT/MIRROR-FINAL.md" "$ROOT/MIRROR.md" 2>/dev/null || true
cp -f "$ROOT/MIRROR-FINAL.md" "$ARCHIVE/MIRROR-FINAL.md"
cp -f "$ROOT/MIRROR-FINAL.md" "$META/MIRROR-FINAL.md"
cp -f "$ROOT/archive/RELEASE-NOTES-final-${RUN_ID}.md" "$ARCHIVE/RELEASE-NOTES-final.md"
cp -f "$ARCHIVE/RELEASE-NOTES-final.md" "$META/RELEASE-NOTES-final.md"

FINAL_META_TGZ="${ARCHIVE}/${UP_REPO}-mirror-metadata-final-${RUN_ID}.tar.gz"
tar -czf "$FINAL_META_TGZ" -C "$ROOT" metadata scripts MIRROR.md MIRROR-FINAL.md 2>/dev/null || mark_warn final-metadata-tar
( cd "$ARCHIVE" && find . -maxdepth 1 -type f \
    \( -name 'MIRROR-FINAL.md' -o -name 'RELEASE-NOTES-final*.md' -o -name "$(basename "$FINAL_META_TGZ")" \) -print0 \
  | sort -z | xargs -0 sha256sum > SHA256SUMS-FINAL.txt )

gh release upload "$TAG" \
  "$ARCHIVE/MIRROR-FINAL.md" \
  "$ARCHIVE/RELEASE-NOTES-final.md" \
  "$FINAL_META_TGZ" \
  "$ARCHIVE/SHA256SUMS-FINAL.txt" \
  --repo "$TGT" --clobber 2>&1 | tail -3 || mark_warn final-upload
gh api "repos/${TGT}/releases/tags/${TAG}" > "$META/archive-release.json" 2>/dev/null || true

DL="${VERIFY_ROOT}/download-${RUN_ID}-$(date +%s)"
mkdir -p "$DL"
gh release download "$TAG" --repo "$TGT" --dir "$DL" 2>&1 | tail -2 || mark_warn release-download
while IFS=$'\t' read -r aid aname; do
  [ -n "$aid" ] || continue
  if [ ! -s "$DL/$aname" ]; then
    gh api -H "Accept: application/octet-stream" "repos/${TGT}/releases/assets/${aid}" \
      > "$DL/$aname" 2>/dev/null || mark_warn "asset-download-${aname}"
  fi
done < <(python3 -c 'import json; d=json.load(open("'$META'/archive-release.json")); [print(a["id"]+"\t"+a["name"]) for a in d.get("assets",[])]' 2>/dev/null)

VERIFY_RC=0
python3 "$SCRIPT_DIR/mirror_archive.py" verify \
  --dir "$ROOT" --archive "$ARCHIVE" --download-dir "$DL" --bare "$BARE" \
  --local-refs "$META/local-refs.txt" --remote-refs "$META/remote-refs.txt" \
  --release-json "$META/archive-release.json" || VERIFY_RC=$?
[ "$VERIFY_RC" -eq 0 ] || mark_warn "verify=${VERIFY_RC}"
cp -f "$META/VERIFY.json" "$ARCHIVE/VERIFY.json" 2>/dev/null || true

VERIFY_META_TGZ="${ARCHIVE}/${UP_REPO}-mirror-metadata-verification-${RUN_ID}.tar.gz"
tar -czf "$VERIFY_META_TGZ" -C "$ROOT" metadata scripts MIRROR.md MIRROR-FINAL.md 2>/dev/null || mark_warn verify-metadata-tar
( cd "$ARCHIVE" && find . -maxdepth 1 -type f \
    \( -name 'VERIFY.json' -o -name "$(basename "$VERIFY_META_TGZ")" \) -print0 \
  | sort -z | xargs -0 sha256sum > SHA256SUMS-VERIFY.txt )
gh release upload "$TAG" "$ARCHIVE/VERIFY.json" "$VERIFY_META_TGZ" "$ARCHIVE/SHA256SUMS-VERIFY.txt" \
  --repo "$TGT" --clobber 2>&1 | tail -3 || mark_warn verify-upload

# Second metadata commit now includes verification.
tar -C "$META" \
  --exclude='attachments/files' \
  --exclude='lfs-objects/*.zip' \
  --exclude='lfs-objects/*.part' \
  -cf - . | tar -C "$WORK/mirror" -xf - 2>/dev/null || true
cp -f "$ROOT/MIRROR-FINAL.md" "$WORK/MIRROR.md" 2>/dev/null || true
git -C "$WORK" add mirror MIRROR.md 2>/dev/null || true
if ! git -C "$WORK" diff --cached --quiet; then
  git -C "$WORK" -c user.name=Xihuan520 -c user.email=624015796@qq.com \
    commit -m "chore(mirror): add verification and final report (${RUN_ID})" 2>&1 | tail -2 || mark_warn final-meta-commit
  git -C "$WORK" push target mirror/archive 2>&1 | tail -2 || mark_warn final-mirror-push
  git -C "$WORK" checkout "$DEFAULT_BRANCH" 2>&1 | tail -1 || true
  git -C "$WORK" merge --no-edit mirror/archive 2>&1 | tail -2 || mark_warn final-default-merge
  git -C "$WORK" push target "$DEFAULT_BRANCH" 2>&1 | tail -2 || mark_warn final-default-push
  git -C "$WORK" push target "$DEFAULT_BRANCH:refs/heads/mirror/archive" 2>&1 | tail -2 || mark_warn final-mirror-push-direct
fi
git ls-remote "$TGT_URL" 2>/dev/null | sort > "$META/remote-refs.txt"
gh api -X PATCH "repos/${TGT}/releases/$(python3 -c 'import json;print(json.load(open("'$META'/archive-release.json")).get("id",""))' 2>/dev/null)" \
  -f body="$(cat "$ARCHIVE/RELEASE-NOTES-final.md")" >/dev/null 2>&1 || mark_warn release-body

python3 - "$ROOT" "$UP" "$TGT" "$RUN_ID" "$DEFAULT_BRANCH" "$SHA" "$TAG" "$RELEASE_URL" \
  "$VERIFY_RC" "$(printf '%s,' "${FAILURES[@]}")" "$(printf '%s,' "${WARNINGS[@]}")" <<'PY'
import json, pathlib, sys
root=pathlib.Path(sys.argv[1]); up,tgt,run,branch,sha,tag,url,vrc,fails,warns=sys.argv[2:12]
def load(p,d=None):
    try: return json.loads((root/p).read_text())
    except Exception: return d if d is not None else {}
stats=load('metadata/STATS.json',{})
verify=load('metadata/VERIFY.json',{})
attach=load('metadata/attachments/manifest.json',{})
ext=load('external-downloads/manifest.json',{})
sync=load('metadata/upstream-release-sync.json',{})
result={
 'upstream':up,'target':tgt,'run_id':run,'default_branch':branch,'mirror_sha':sha,
 'archive_tag':tag,'release_url':url,'verify_rc':int(vrc or 0),'verify_ok':bool(verify.get('ok')),
 'failures':[x for x in fails.split(',') if x], 'warnings':[x for x in warns.split(',') if x],
 'stats':{k:stats.get(k) for k in ('branches','tags','issues','pull_requests','issue_comments','pr_reviews','pr_review_comments','timeline_events','releases','release_assets','forks','contributors','labels','actions_runs','metadata_errors','has_pages','license')},
 'attachments':{k:attach.get(k) for k in ('urls_total','candidate_attachments','downloaded_or_cached','failed','bytes')},
 'external_files':{k:ext.get(k) for k in ('candidates','downloaded_or_cached','failed','bytes')},
 'upstream_release_sync':sync.get('assets',{}),
}
ok_release=bool(url) and not result['failures'] and result['verify_ok'] and not result['warnings']
result['status']='ok' if ok_release else ('failed' if (not url or result['failures'] or result['verify_rc'] not in (0,2)) else 'complete-with-warnings')
(root/'RESULT.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False,indent=2))
PY

mkdir -p "$DELIVER"
for f in MIRROR.md MIRROR-FINAL.md RESULT.json; do [ -f "$ROOT/$f" ] && cp -f "$ROOT/$f" "$DELIVER/"; done
for f in "$ARCHIVE"/RELEASE-NOTES-final.md "$ARCHIVE"/SHA256SUMS.txt "$ARCHIVE"/SHA256SUMS-FINAL.txt \
         "$ARCHIVE"/SHA256SUMS-VERIFY.txt "$META/VERIFY.json" "$META/STATS.json" \
         "$META/archive-release.json" "$META/upstream-release-sync.json" \
         "$META/source-tree-sha256.txt" "$META/lfs-objects/lfs-verification.json" \
         "$META/attachments/manifest.json" "$META/attachments/failures.json" \
         "$ROOT/external-downloads/manifest.json" "$ROOT/external-downloads/failures.json"; do
  [ -f "$f" ] && cp -f "$f" "$DELIVER/" 2>/dev/null || true
done
cp -f "$LOG" "$DELIVER/last-run.log" 2>/dev/null || true
cp -f "$SCRIPT_DIR"/*.py "$DELIVER/" 2>/dev/null || true
cp -f "$0" "$DELIVER/run-uniknect-mirror.sh" 2>/dev/null || true
cp -af "$META/upstream-releases" "$DELIVER/upstream-releases" 2>/dev/null || true
cp -af "$META/wiki-pages" "$DELIVER/wiki-pages" 2>/dev/null || true

ELAPSED=$(( $(date +%s)-START_TS ))
log "DONE elapsed=${ELAPSED}s status=$(python3 -c 'import json;print(json.load(open("'$ROOT'/RESULT.json"))["status"])' 2>/dev/null || echo unknown)"
log "release=${RELEASE_URL}"
exit 0
