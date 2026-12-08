// The prompt to start an Atelier/agent session on a hub repo: the work itself
// lives in that repo's ISSUES.md, not here.
export const launchPrompt = (hub) =>
  `Read ISSUES.md in ${hub} (start with the [P1]-[P3] portfolio consolidation and starred-repo candidate items under ## Open) and any staged files in reference/ or campaigns/. Plan and implement the highest-priority item first, keeping existing tests green.`;

export function copy(text) {
  return navigator.clipboard.writeText(text);
}
