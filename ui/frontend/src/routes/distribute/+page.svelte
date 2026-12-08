<script>
  import { onMount } from 'svelte';
  import { launchPrompt, copy } from '$lib/util';
  import { suite, loadSuite } from '$lib/stores';

  let copied = '';

  onMount(loadSuite);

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
