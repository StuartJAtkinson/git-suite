<script>
  import { onMount } from 'svelte';
  import Issue from '$lib/Issue.svelte';
  import { suite, loadSuite } from '$lib/stores';

  onMount(loadSuite);

  $: hubs = ($suite?.hubs ?? []).filter((h) => h.issues.open.length);
</script>

<div class="page-header">
  <h1>Features</h1>
  <p class="sub">
    What each hub still needs, read straight from the open items in its <code>ISSUES.md</code>:
    features to absorb from satellites and stars, defects, and decisions waiting on you.
  </p>
</div>

{#if !$suite}
  <p class="loading">Loading…</p>
{:else if hubs.length === 0}
  <p class="empty">No hub has open items in its ISSUES.md.</p>
{:else}
  {#each hubs as h (h.name)}
    <div class="section">
      <div class="section-head">
        <h2>{h.name} <span class="muted small">{h.leaf_name}</span></h2>
        <span class="muted small">
          {h.issues.open.length} open · {h.issues.resolved} resolved
          {#if h.issues.needs_input} · {h.issues.needs_input} needs input{/if}
        </span>
      </div>
      {#each h.issues.open as item}
        <Issue {item} />
      {/each}
    </div>
  {/each}
{/if}
