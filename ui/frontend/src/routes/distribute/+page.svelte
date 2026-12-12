<script>
  import { onMount } from 'svelte';
  import { launchPrompt, copy } from '$lib/util';
  import { suite, loadSuite } from '$lib/stores';
  import { api } from '$lib/api';

  let copied = '';
  let considerations = null;
  let considerationError = '';

  onMount(loadSuite);
  onMount(() => { loadConsiderations(); });

  async function loadConsiderations() {
    considerationError = '';
    try {
      considerations = await api.considerations();
    } catch (error) {
      considerationError = error.message;
    }
  }

  $: hubs = $suite?.hubs ?? [];
  // The plan of features to distribute: every prioritised open item, P1 first.
  $: queue = hubs
    .flatMap((h) => h.issues.open.filter((i) => i.priority).map((i) => ({ ...i, hub: h.name })))
    .sort((a, b) => a.priority.localeCompare(b.priority) || a.hub.localeCompare(b.hub));

  async function copyPrompt(hub) {
    await copy(launchPrompt(hub));
    copied = hub;
    setTimeout(() => (copied = ''), 1500);
  }
</script>

<div class="page-header">
  <h1>Distribute</h1>
  <p class="sub">
    The prioritised work across every hub, in the order it should be handed out. Each hub's
    share is done inside that hub's own repo — copy the prompt, start a session there.
  </p>
</div>

<section aria-labelledby="considerations-title">
  <h2 id="considerations-title">Project considerations</h2>
  <p class="muted">Review overlap before starting a project. Record decisions in the originating Atelier session.</p>
  <button class="ghost sm" on:click={loadConsiderations}>Refresh considerations</button>
  {#if considerationError}
    <p role="alert">Could not load considerations: {considerationError}</p>
  {:else if considerations === null}
    <p class="loading">Loading considerations…</p>
  {:else if considerations.length === 0}
    <p class="empty">No proposals yet. Submit one through the git-suite MCP.</p>
  {:else}
    {#each considerations as item (item.id)}
      <details>
        <summary>{item.title} — {item.decision ? 'Decided' : 'Open'}</summary>
        <p>{item.outcome}</p>
        <p>Suggested: {item.recommendation.action.replaceAll('_', ' ')}{item.recommendation.target ? ' · ' + item.recommendation.target : ''}. {item.recommendation.reason}</p>
        {#if item.decision}
          <p>Decision: {item.decision.action.replaceAll('_', ' ')}{item.decision.target ? ' · ' + item.decision.target : ''}. {item.decision.rationale}</p>
        {/if}
        {#if item.matches.length}
          <ul>
            {#each item.matches as match}
              <li><code>{match.source}</code>: {match.excerpt}</li>
            {/each}
          </ul>
        {/if}
        {#if item.decision?.target && ['continue_existing', 'extend_hub', 'reuse_component'].includes(item.decision.action)}
          <button class="ghost sm" on:click={async () => {
            await copy(`Read ISSUES.md in ${item.decision.target} and review git-suite consideration ${item.id} via gitsuite://considerations. Confirm scope before implementing.`);
            copied = item.id;
          }}>{copied === item.id ? 'Copied' : 'Copy launch prompt'}</button>
        {/if}
      </details>
    {/each}
  {/if}
</section>

<h2>Prioritised hub work</h2>

{#if !$suite}
  <p class="loading">Loading…</p>
{:else if queue.length === 0}
  <p class="empty">No prioritised items — nothing is waiting to be distributed.</p>
{:else}
  <table>
    <thead>
      <tr><th>Priority</th><th>Item</th><th>Hub</th><th></th></tr>
    </thead>
    <tbody>
      {#each queue as item}
        <tr>
          <td><span class="badge {item.priority.toLowerCase()}">{item.priority}</span></td>
          <td>
            <strong>{item.title}</strong>
            {#if item.detail}<p class="muted small">{item.detail}</p>{/if}
          </td>
          <td><a href="/suite?hub={item.hub}">{item.hub}</a></td>
          <td>
            <button class="ghost sm" on:click={() => copyPrompt(item.hub)}>
              {copied === item.hub ? 'Copied' : 'Copy prompt'}
            </button>
          </td>
        </tr>
      {/each}
    </tbody>
  </table>
{/if}
