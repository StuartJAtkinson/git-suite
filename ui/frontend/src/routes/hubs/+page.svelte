<script>
  import { onMount } from 'svelte';
  import Repo from '$lib/Repo.svelte';
  import { suite, loadSuite } from '$lib/stores';

  onMount(loadSuite);

  $: rows = $suite?.repos ?? [];
  $: hubs = $suite?.hubs ?? [];
  $: byKey = Object.fromEntries(rows.map((r) => [r.key, r]));
  $: leafName = Object.fromEntries(($suite?.leaves ?? []).map((l) => [l.slug, l.name]));
  $: keeps = rows.filter((r) => r.role === 'keep');
  $: roleless = rows.filter((r) => r.kind === 'owned' && !r.role);
</script>

<div class="page-header">
  <h1>Hubs &amp; Satellites</h1>
  <p class="sub">
    Every owned repo's role — hub leader, satellite of a hub, or standalone keep — with its
    local checkout, leaf and last push.
  </p>
</div>

{#if !$suite}
  <p class="loading">Loading…</p>
{:else}
  {#each hubs as h (h.name)}
    {@const open = h.issues.open}
    <div class="section">
      <div class="section-head">
        <h2><a href="/suite?hub={h.name}">{h.name}</a> <span class="muted small">{h.leaf_name}</span></h2>
        <span class="small">
          {#if h.local}<span class="tag ok">local</span>{:else}<span class="tag none">no checkout</span>{/if}
          {#each h.staged as s}<span class="tag doc">{s}/ staged</span>{/each}
          {#each ['P1', 'P2', 'P3'] as p}
            {#if open.some((i) => i.priority === p)}
              <span class="badge {p.toLowerCase()}">{p} {open.filter((i) => i.priority === p).length}</span>
            {/if}
          {/each}
          <span class="muted">{open.length} open · {h.issues.resolved} resolved</span>
        </span>
      </div>
      <p class="sub">{h.description}</p>
      {#if h.satellites.length}
        <div class="repo-list">
          {#each h.satellites as name (name)}
            {@const r = byKey[name]}
            <div class="repo-row">
              {#if r}
                <Repo {r} />
                <span class="muted small">{leafName[r.leaf] ?? 'unplaced'}</span>
                <span class="muted small">{r.language}</span>
                <span class="muted small">{r.pushed_at.slice(0, 10)}</span>
              {:else}
                <span class="repo-name">{name}</span>
                <span class="tag none">not on GitHub</span>
              {/if}
            </div>
          {/each}
        </div>
      {:else}
        <p class="empty">No satellites.</p>
      {/if}
    </div>
  {/each}

  <div class="section">
    <div class="section-head"><h2>Keeps</h2></div>
    {#if keeps.length}
      <div class="repo-list">
        {#each keeps as r (r.key)}
          <div class="repo-row">
            <Repo {r} />
            <span class="muted small">{leafName[r.leaf] ?? 'unplaced'}</span>
          </div>
        {/each}
      </div>
    {:else}
      <p class="empty">None.</p>
    {/if}
  </div>

  {#if roleless.length}
    <div class="section">
      <div class="section-head"><h2>Owned repos with no role in the plan</h2></div>
      <div class="repo-list">
        {#each roleless as r (r.key)}
          <div class="repo-row"><Repo {r} /></div>
        {/each}
      </div>
    </div>
  {/if}
{/if}
