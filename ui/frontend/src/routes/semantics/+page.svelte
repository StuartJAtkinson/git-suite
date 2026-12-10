<script>
  import { onMount } from 'svelte';
  import { api } from '$lib/api';
  import { suite, suiteError, loadSuite } from '$lib/stores';

  let leaf = '';
  let candidates = [];
  let busy = false;

  onMount(loadSuite);

  $: leaves = $suite?.leaves ?? [];
  $: chosen = leaves.find((l) => l.slug === leaf);
  $: concept = chosen?.concept;

  async function suggest(slug) {
    leaf = slug;
    candidates = [];
    busy = true;
    suiteError.set('');
    try {
      const r = await fetch(`/api/semantics/${slug}/suggest`);
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
      candidates = (await r.json()).candidates;
    } catch (e) {
      suiteError.set(e.message);
    } finally {
      busy = false;
    }
  }

  async function assign(qid) {
    busy = true;
    suiteError.set('');
    try {
      await api.assign(leaf, qid);
      await loadSuite(true);
      candidates = [];
    } catch (e) {
      suiteError.set(e.message);
    } finally {
      busy = false;
    }
  }

  async function unassign() {
    await fetch(`/api/semantics/${leaf}`, { method: 'DELETE' });
    await loadSuite(true);
  }
</script>

<div class="page-header">
  <h1>Semantics</h1>
  <p class="sub">
    The Wikidata concept behind each leaf — what the group <em>is</em>, beyond the repos in it.
    Candidates come from Wikidata and are ranked by the leaf's name and by what its repos
    actually hold.
  </p>
</div>

{#if !$suite}
  <p class="loading">Loading…</p>
{:else}
  <div class="bar">
    <select value={leaf} on:change={(e) => suggest(e.currentTarget.value)}>
      <option value="">Pick a leaf…</option>
      {#each leaves as l}
        <option value={l.slug}>{l.name}{l.concept ? ` — ${l.concept.label}` : ''}</option>
      {/each}
    </select>
    {#if concept}
      <span class="chip">{concept.label}</span>
      <span class="muted small">{concept.description}</span>
      <a href="https://www.wikidata.org/wiki/{concept.qid}" target="_blank" rel="noreferrer">{concept.qid}</a>
      <button class="ghost sm" on:click={unassign}>Unassign</button>
    {/if}
  </div>

  {#if busy}<p class="loading">Working…</p>{/if}

  {#if concept && concept.parents?.length}
    <div class="section">
      <div class="section-head"><h2>Subclass of</h2></div>
      <p>
        {#each concept.parents as p}
          <a class="repo-chip" href="https://www.wikidata.org/wiki/{p.qid}" target="_blank" rel="noreferrer">
            {p.label || p.qid}
          </a>
        {/each}
      </p>
    </div>
  {/if}

  {#if candidates.length}
    <div class="section">
      <div class="section-head"><h2>Candidates for {chosen?.name}</h2></div>
      <table>
        <thead>
          <tr><th>Concept</th><th>Description</th><th class="num">Score</th><th class="num">Words</th><th class="num">Embedding</th><th></th></tr>
        </thead>
        <tbody>
          {#each candidates as c (c.qid)}
            <tr>
              <td>
                <a href="https://www.wikidata.org/wiki/{c.qid}" target="_blank" rel="noreferrer">{c.label}</a>
                {#if c.is_class}<span class="tag ok">class</span>{/if}
              </td>
              <td class="desc">{c.description}</td>
              <td class="num">{c.score}</td>
              <td class="num">{c.lexical_score}</td>
              <td class="num">{c.name_score}</td>
              <td><button class="sm" disabled={busy} on:click={() => assign(c.qid)}>Assign</button></td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}

  <div class="section">
    <div class="section-head"><h2>Assigned</h2></div>
    <table>
      <thead><tr><th>Leaf</th><th>Concept</th><th>Subclass of</th></tr></thead>
      <tbody>
        {#each leaves.filter((l) => l.concept) as l (l.slug)}
          <tr>
            <td>{l.name}</td>
            <td><a href="https://www.wikidata.org/wiki/{l.concept.qid}" target="_blank" rel="noreferrer">{l.concept.label}</a></td>
            <td class="desc">{l.concept.parents?.map((p) => p.label || p.qid).join(', ')}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{/if}

<style>
  .chip {
    background: var(--info-bg);
    color: #1e40af;
    border-radius: 4px;
    padding: 0.15rem 0.5rem;
    font-size: 0.8rem;
    font-weight: 600;
  }
  td.desc { color: var(--muted-text); }
</style>
