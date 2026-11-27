#!/usr/bin/env bash
# ==============================================================================
# GitHub Repository Hardening & Settings Bootstrap (`gh` CLI)
# ==============================================================================
# Standardizes settings on a newly created GitHub repository (Organization or
# Personal) using `gh api`. Safe to re-run (idempotent).
#
# Usage:
#   bash configure-gh-repo.sh <REPO_URL_OR_SLUG>
#
# Accepted input formats:
#   - https://github.com/my-org/my-repo
#   - https://github.com/my-org/my-repo.git
#   - git@github.com:my-org/my-repo.git
#   - my-org/my-repo
#
# Optional environment overrides:
#   REQUIRED_APPROVALS=1 ADMIN_BYPASS_MODE=always bash configure-gh-repo.sh my-org/my-repo
# ==============================================================================

set -euo pipefail

# ========================== CONFIGURATION =====================================
RAW_REPO="${1:-}"

# PR & Merge Preferences
REQUIRED_APPROVALS="${REQUIRED_APPROVALS:-0}"       # 0 for solo repos, 1+ for team repos
ALLOW_REBASE_MERGE="${ALLOW_REBASE_MERGE:-false}"   # Squash-only by default (clean linear history)

# Ruleset Configuration
RULESET_NAME="${RULESET_NAME:-Protect default branch}"
# Bypass mode for Repository Admins (role id 5):
#   "pull_request" = admins must still open a PR, but can bypass review/check blocks
#   "always"       = admins can also push directly in emergencies
#   "none"         = no bypass actors added
ADMIN_BYPASS_MODE="${ADMIN_BYPASS_MODE:-pull_request}"
# ==============================================================================

log()  { printf "\n\033[1;34m==>\033[0m \033[1m%s\033[0m\n" "$*"; }
ok()   { printf "  \033[1;32m[OK]\033[0m %s\n" "$*"; }
warn() { printf "  \033[1;33m[WARN]\033[0m %s\n" "$*"; }
err()  { printf "  \033[1;31m[ERROR]\033[0m %s\n" "$*" >&2; exit 1; }

# -------------------------- 1. Parse & Validate -------------------------------
if [[ -z "$RAW_REPO" ]]; then
  err "Missing repository URL or slug. Usage: bash $0 <https://github.com/org/repo | org/repo>"
fi

for cmd in gh jq; do
  command -v "$cmd" &>/dev/null || err "'$cmd' is required but not installed."
done

# Normalize URL / SSH / slug into "owner/repo"
OWNER_REPO=$(echo "$RAW_REPO" \
  | sed -E 's#^git@github\.com:##; s#^ssh://git@github\.com/##; s#^https?://github\.com/##; s#\.git$##; s#/$##')

if ! [[ "$OWNER_REPO" =~ ^[A-Za-z0-9._-]+/[A-Za-z0-9._-]+$ ]]; then
  err "Could not parse 'owner/repo' from input: '$RAW_REPO' (parsed: '$OWNER_REPO')"
fi

log "1/6 Verifying GitHub CLI auth & admin access to '${OWNER_REPO}'"
gh auth status >/dev/null 2>&1 || err "Not logged into GitHub CLI. Run 'gh auth login' first."

REPO_JSON=$(gh api "repos/${OWNER_REPO}" 2>&1) || {
  err "Cannot access '${OWNER_REPO}'. Check repo name or authorize your token for Org SAML SSO:\n$REPO_JSON"
}

IS_ADMIN=$(echo "$REPO_JSON" | jq -r '.permissions.admin // false')
if [[ "$IS_ADMIN" != "true" ]]; then
  err "Your account does not have Admin permissions on '${OWNER_REPO}'."
fi

OWNER_TYPE=$(echo "$REPO_JSON" | jq -r '.owner.type')
VISIBILITY=$(echo "$REPO_JSON" | jq -r '.visibility')
DEFAULT_BRANCH=$(echo "$REPO_JSON" | jq -r '.default_branch')
ok "Verified Admin access (${OWNER_TYPE} repo, visibility: ${VISIBILITY}, default branch: ${DEFAULT_BRANCH})"

# -------------------------- 2. Features & Merge Strategy ----------------------
log "2/6 Configuring repository features & pull request merge settings"
gh api --method PATCH "repos/${OWNER_REPO}" --input - >/dev/null <<EOF
{
  "has_issues": true,
  "has_wiki": false,
  "has_projects": false,
  "has_discussions": false,
  "allow_squash_merge": true,
  "squash_merge_commit_title": "PR_TITLE",
  "squash_merge_commit_message": "PR_BODY",
  "allow_merge_commit": false,
  "allow_rebase_merge": ${ALLOW_REBASE_MERGE},
  "delete_branch_on_merge": true,
  "allow_update_branch": true
}
EOF
ok "Disabled Wiki/Projects/Discussions; enforced Squash merge (PR title + body) & auto-delete head branches"

# Enable auto-merge separately in case the org plan restricts it on private repos
if gh api --method PATCH "repos/${OWNER_REPO}" -F allow_auto_merge=true >/dev/null 2>&1; then
  ok "Enabled Pull Request auto-merge"
else
  warn "Skipped 'allow_auto_merge' (not available on this organization's billing plan for ${VISIBILITY} repos)"
fi

# -------------------------- 3. Dependabot & Secret Protection -----------------
log "3/6 Enabling Dependabot & Secret Scanning"
if gh api --method PUT "repos/${OWNER_REPO}/vulnerability-alerts" >/dev/null 2>&1; then
  ok "Enabled Dependabot vulnerability alerts"
else
  warn "Could not enable Dependabot vulnerability alerts (may be managed centrally by Org policy)"
fi

if gh api --method PUT "repos/${OWNER_REPO}/automated-security-fixes" >/dev/null 2>&1; then
  ok "Enabled Dependabot automated security updates"
else
  warn "Could not enable Dependabot automated security updates"
fi

# Note: On Organization private/internal repos, Secret Scanning requires GitHub Secret Protection / GHAS
SEC_ERR=$(gh api --method PATCH "repos/${OWNER_REPO}" --input - 2>&1 >/dev/null <<'EOF'
{
  "security_and_analysis": {
    "secret_scanning": { "status": "enabled" },
    "secret_scanning_push_protection": { "status": "enabled" }
  }
}
EOF
) && {
  ok "Enabled Secret Scanning + Push Protection"
} || {
  warn "Skipped Secret Scanning + Push Protection (on Org ${VISIBILITY} repos, this requires a GitHub Secret Protection / GHAS license or is locked by an Org security configuration)"
}

# -------------------------- 4. Actions Token Least Privilege ------------------
log "4/6 Locking down GitHub Actions default GITHUB_TOKEN permissions"
if gh api --method PUT "repos/${OWNER_REPO}/actions/permissions/workflow" \
  -f default_workflow_permissions=read \
  -F can_approve_pull_request_reviews=false >/dev/null 2>&1; then
  ok "Set GITHUB_TOKEN to read-only by default & blocked Actions from approving PRs"
else
  warn "Could not modify Actions workflow permissions (likely enforced at the Organization level already)"
fi

# -------------------------- 5. Default-Branch Ruleset -------------------------
log "5/6 Applying idempotent branch ruleset ('${RULESET_NAME}')"

# Note: Rulesets require at least 1 commit/branch to exist if targeting ~DEFAULT_BRANCH,
# though GitHub allows creating ~DEFAULT_BRANCH rulesets even on empty repos.
if [[ "$ADMIN_BYPASS_MODE" == "none" ]]; then
  BYPASS_JSON="[]"
else
  # actor_id 5 = Repository Admin role
  BYPASS_JSON=$(jq -n --arg mode "$ADMIN_BYPASS_MODE" '[
    {
      "actor_id": 5,
      "actor_type": "RepositoryRole",
      "bypass_mode": $mode
    }
  ]')
fi

RULESET_PAYLOAD=$(jq -n \
  --arg name "$RULESET_NAME" \
  --argjson approvals "$REQUIRED_APPROVALS" \
  --argjson bypass "$BYPASS_JSON" \
  '{
    name: $name,
    target: "branch",
    enforcement: "active",
    bypass_actors: $bypass,
    conditions: {
      ref_name: {
        include: ["~DEFAULT_BRANCH"],
        exclude: []
      }
    },
    rules: [
      { type: "deletion" },
      { type: "non_fast_forward" },
      {
        type: "pull_request",
        parameters: {
          required_approving_review_count: $approvals,
          dismiss_stale_reviews_on_push: true,
          require_code_owner_review: false,
          require_last_push_approval: false,
          required_review_thread_resolution: true
        }
      }
    ]
  }')

EXISTING_RULESETS=$(gh api "repos/${OWNER_REPO}/rulesets" 2>/dev/null || echo "[]")
MATCHING_ID=$(echo "$EXISTING_RULESETS" | jq -r --arg name "$RULESET_NAME" '.[] | select(.name == $name) | .id' | head -n1)
OTHER_RULESETS=$(echo "$EXISTING_RULESETS" | jq -r --arg name "$RULESET_NAME" '.[] | select(.name != $name) | "\(.name) (id: \(.id))"')

if [[ -n "$OTHER_RULESETS" ]]; then
  warn "Other repo rulesets already exist (review in UI to avoid duplicate rules): $(echo "$OTHER_RULESETS" | tr '\n' '; ')"
fi

if [[ -n "$MATCHING_ID" ]]; then
  gh api --method PUT "repos/${OWNER_REPO}/rulesets/${MATCHING_ID}" --input - <<<"$RULESET_PAYLOAD" >/dev/null
  ok "Updated existing ruleset '${RULESET_NAME}' (id: ${MATCHING_ID})"
else
  NEW_ID=$(gh api --method POST "repos/${OWNER_REPO}/rulesets" --input - <<<"$RULESET_PAYLOAD" | jq -r '.id')
  ok "Created new ruleset '${RULESET_NAME}' (id: ${NEW_ID})"
fi

# -------------------------- 6. Verification Summary ---------------------------
log "6/6 Verification Summary for '${OWNER_REPO}'"
gh api "repos/${OWNER_REPO}" | jq '{
  full_name,
  visibility,
  default_branch,
  features: { has_issues, has_wiki, has_projects, has_discussions },
  pr_merging: {
    allow_squash_merge,
    squash_merge_commit_title,
    squash_merge_commit_message,
    allow_merge_commit,
    allow_rebase_merge,
    allow_auto_merge,
    delete_branch_on_merge,
    allow_update_branch
  }
}'
