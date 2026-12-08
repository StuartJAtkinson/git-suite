<script>
  import { onMount } from 'svelte';
  import { page } from '$app/stores';
  import Issue from '$lib/Issue.svelte';
  import { launchPrompt, copy } from '$lib/util';
  import { suite, loadSuite } from '$lib/stores';

  let picked = '';
  let copied = false;

  onMount(loadSuite);

  $: hubs = $suite?.hubs ?? [];
  $: hub = hubs.find((h) => h.name === (picked || $page.url.searchParams.get('hub'))) ?? hubs[0];
  $: leaf = ($suite?.leaves ?? []).find((l) => l.slug === hub?.leaf);
  $: byKey = Object.fromEntries(($suite?.repos ?? []).map((r) => [r.key, r]));
  // A flow side is written in TAXONOMY.md as a hub repo, a leaf name, or
  // "Leaf (`repo`)": resolve it to a hub so the two ends can link to each other.
  const hubOf = (text) =>
    hubs.find(
      (h) =>
        text.includes(h.name) ||
        text.replace(/[`()]/g, '').trim().toLowerCase() === h.leaf_name.toLowerCase()
    )?.name;
  $: flows = ($suite?.flows ?? [])
    .map((f) => ({ ...f, fromHub: hubOf(f.from), toHub: hubOf(f.to) }))
    .filter((f) => f.fromHub === hub?.name || f.toHub === hub?.name);

  async function copyPrompt() {
    await copy(launchPrompt(hub.name));
    copied = true;
    setTimeout(() => (copied = false), 1500);
  }
</script>

<div class="page-header">
  <h1>Domain Suite</h1>
  <p class="sub">
    The software each domain is heading towards: the hub's scope, what it builds on, what
    feeds it, and how far along its own roadmap and issues are.
  </p>
</div>

{#if !$suite}
  <p class="loading">Loading…</p>
{:else if !hub}
  <p class="empty">No hubs in the plan yet.</p>
{:else}
  <div class="bar">
    <select value={hub.name} on:change={(e) => (picked = e.currentTarget.value)}>
      {#each hubs as h}<option value={h.name}>{h.name}</option>{/each}
    </select>
    {#if byKey[hub.name]?.url}
      <a href={byKey[hub.name].url} target="_blank" rel="noreferrer">GitHub</a>
    {/if}
    <span class="spacer"></span>
    <button class="sm" on:click={copyPrompt}>{copied ? 'Copied' : 'Copy launch prompt'}</button>
  </div>

  <div class="card">
    <h2>{hub.leaf_name}</h2>
    <p class="sub">{leaf?.description ?? ''}</p>
    <h3>The suite</h3>
    <p>{hub.description}</p>
    <p class="muted"><strong>Boundary.</strong> {hub.boundary}</p>

    <h3>Builds on</h3>
    <p>
      {#each hub.alternatives.oss ?? [] as o}<span class="repo-chip">{o}</span>{/each}
      {#each hub.alternatives.commercial ?? [] as c}<span class="repo-chip alt">{c}</span>{/each}
      {#if !(hub.alternatives.oss?.length || hub.alternatives.commercial?.length)}
        <span class="empty">Nothing recorded.</span>
      {/if}
    </p>

    <h3>Cross-hub flows</h3>
    {#if flows.length}
      <ul>
        {#each flows as f}
          <li>
            {#if f.fromHub === hub.name}<strong>{f.from}</strong>{:else if f.fromHub}<a href="/suite?hub={f.fromHub}">{f.from}</a>{:else}{f.from}{/if}
            →
            {#if f.toHub === hub.name}<strong>{f.to}</strong>{:else if f.toHub}<a href="/suite?hub={f.toHub}">{f.to}</a>{:else}{f.to}{/if}
            — {f.feature}
          </li>
        {/each}
      </ul>
    {:else}
      <p class="empty">None recorded in TAXONOMY.md.</p>
    {/if}

    <h3>Satellites</h3>
    {#if hub.satellites.length}
      <p>
        {#each hub.satellites as name}
          {@const r = byKey[name]}
          {#if r?.url}<a class="repo-chip" href={r.url} target="_blank" rel="noreferrer">{name}</a>{:else}<span class="repo-chip">{name}</span>{/if}
        {/each}
      </p>
    {:else}
      <p class="empty">None.</p>
    {/if}
  </div>

  <div class="section">
    <div class="section-head">
      <h2>Open items</h2>
      <span class="muted small">
        {hub.issues.open.length} open · {hub.issues.resolved} resolved
        {#if hub.issues.needs_input} · {hub.issues.needs_input} needs input{/if}
      </span>
    </div>
    {#each hub.issues.open as item}
      <Issue {item} />
    {:else}
      <p class="empty">Nothing open.</p>
    {/each}
  </div>

  <div class="section">
    <details>
      <summary>ROADMAP.md</summary>
      <pre class="preview-box">{hub.roadmap || '(no ROADMAP.md in the local checkout)'}</pre>
    </details>
  </div>
{/if}
