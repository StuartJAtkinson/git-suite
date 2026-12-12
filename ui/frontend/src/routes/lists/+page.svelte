<script>
  import { onMount } from 'svelte';
  import { api } from '$lib/api';
  import Repo from '$lib/Repo.svelte';
  import { suite, suiteError, loadSuite } from '$lib/stores';

  const FILTERS = [
    ['all', 'All'],
    ['owned', 'Owned'],
    ['star', 'Stars'],
    ['unlisted', 'Unlisted'],
    ['gone', 'Gone'],
  ];

  let q = '';
  let filter = 'all';
  let leaf = '';
  let busy = '';
  let dragSlug = '';
  let overSlug = '';

  onMount(loadSuite);

  $: rows = $suite?.repos ?? [];
  $: leafStars = rows.reduce((m, r) => {
    if (r.leaf) m[r.leaf] = (m[r.leaf] || 0) + (r.stars || 0);
    return m;
  }, {});
  $: leafCount = rows.reduce((m, r) => {
    if (r.leaf) m[r.leaf] = (m[r.leaf] || 0) + 1;
    return m;
  }, {});
  // The leaves come in the order the user arranged them; the app imposes none.
  $: leaves = $suite?.leaves ?? [];
  $: shown = rows.filter(
    (r) =>
      (leaf ? r.leaf === leaf : true) &&
      (filter === 'all' ||
        (filter === 'unlisted' ? !r.leaf : filter === 'gone' ? !r.live : r.kind === filter)) &&
      (!q || `${r.key} ${r.description}`.toLowerCase().includes(q.toLowerCase()))
  );

  const count = (id, rows) =>
    rows.filter((r) =>
      id === 'all' ? true : id === 'unlisted' ? !r.leaf : id === 'gone' ? !r.live : r.kind === id
    ).length;

  async function settle(repo, clump) {
    busy = repo;
    suiteError.set('');
    try {
      await api.settle(repo, clump || null);
      await loadSuite(true);
    } catch (e) {
      suiteError.set(e.message);
    } finally {
      busy = '';
    }
  }

  function onDragStart(slug) {
    dragSlug = slug;
  }

  async function onDrop(slug) {
    const from = leaves.findIndex((l) => l.slug === dragSlug);
    const to = leaves.findIndex((l) => l.slug === slug);
    dragSlug = '';
    overSlug = '';
    if (from < 0 || to < 0 || from === to) return;
    const next = leaves.map((l) => l.slug);
    next.splice(to, 0, next.splice(from, 1)[0]);
    suiteError.set('');
    try {
      await api.leafOrder(next);
      await loadSuite(true);
    } catch (e) {
      suiteError.set(e.message);
    }
  }
</script>

<div class="page-header">
  <h1>Lists</h1>
  <p class="sub">
    Every owned repo and star, filed into leaves. The leaves are what
    <code>tools/bootstrap_lists.py</code> syncs to your GitHub User Lists.
  </p>
</div>

{#if !$suite}
  <p class="loading">Loading…</p>
{:else}
  <div class="bar">
    <input placeholder="Search name or description…" bind:value={q} />
    {#each FILTERS as [id, label]}
      <button class="sm {filter === id ? '' : 'ghost'}" on:click={() => (filter = id)}>
        {label} ({count(id, rows)})
      </button>
    {/each}
  </div>

  <div class="lists">
    <aside>
      <button class="ghost sm" class:active={leaf === ''} on:click={() => (leaf = '')}>
        All leaves ({rows.length})
      </button>
      <p class="muted order-hint">Drag a leaf to rearrange the order.</p>
      {#each leaves as l (l.slug)}
        <button
          class="ghost sm"
          class:active={leaf === l.slug}
          class:over={overSlug === l.slug}
          draggable="true"
          title={l.description}
          on:click={() => (leaf = l.slug)}
          on:dragstart={() => onDragStart(l.slug)}
          on:dragover={(e) => {
            e.preventDefault();
            overSlug = l.slug;
          }}
          on:dragleave={() => (overSlug = '')}
          on:drop={(e) => {
            e.preventDefault();
            onDrop(l.slug);
          }}
        >
          {l.name} <span class="quiet">{(leafStars[l.slug] || 0).toLocaleString()}★</span>
        </button>
      {/each}
    </aside>

    <table>
      <thead>
        <tr><th>Repo</th><th>Leaf</th><th>Lang</th><th class="num">Stars</th><th>Description</th></tr>
      </thead>
      <tbody>
        {#each shown as r (r.key)}
          <tr class:gone={!r.live}>
            <td><Repo {r} /></td>
            <td>
              {#if r.live}
                <select
                  value={r.leaf ?? ''}
                  disabled={busy === r.key}
                  on:change={(e) => settle(r.key, e.currentTarget.value)}
                >
                  <option value="">— unplaced —</option>
                  {#each leaves as l}<option value={l.slug}>{l.name}</option>{/each}
                </select>
              {:else}
                <button class="ghost sm" disabled={busy === r.key} on:click={() => settle(r.key, null)}>
                  Forget
                </button>
              {/if}
            </td>
            <td>{r.language}</td>
            <td class="num">{r.stars}</td>
            <td class="desc">{r.description}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{/if}

<style>
  .lists { display: grid; grid-template-columns: 230px 1fr; gap: 1rem; align-items: start; }
  aside { display: flex; flex-direction: column; gap: 0.2rem; }
  aside button { text-align: left; cursor: grab; }
  aside button.active { background: var(--info-bg); color: #1e40af; }
  aside button.over { border-color: var(--brand); }
  .order-hint { margin: 0 0 0.3rem; font-size: 0.78rem; }
  tr.gone td { opacity: 0.55; }
  td.desc { color: var(--muted-text); max-width: 520px; }
</style>
