<script>
  // One repo as a GitHub link plus its status chips.
  export let r;
</script>

<span class="name">
  {#if r.url}<a href={r.url} target="_blank" rel="noreferrer">{r.key}</a>{:else}{r.key}{/if}
</span>
<span class="tag {r.kind}">{r.kind}</span>
{#if r.role}<span class="tag ok">{r.role === 'satellite' ? `→ ${r.hub}` : r.role}</span>{/if}
{#if r.private}<span class="tag">private</span>{/if}
{#if r.archived}<span class="tag arch">archived</span>{/if}
{#if r.fork}<span class="tag">fork</span>{/if}
{#if r.kind === 'owned' && !r.local}<span class="tag none">no checkout</span>{/if}
{#if !r.live}<span class="tag none">gone</span>{/if}

<style>
  .name { font-family: var(--mono); font-size: 0.85rem; }
  .tag { margin-left: 0.35rem; }
  .tag.star { background: #fef9c3; color: #854d0e; }
  .tag.owned { background: #e0e7ff; color: #3730a3; }
</style>
