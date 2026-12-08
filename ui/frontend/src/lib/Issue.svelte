<script>
  // One open item from a hub's ISSUES.md.
  export let item;
</script>

<div class="issue">
  <span class="badge {item.priority ? item.priority.toLowerCase() : 'p4'}">{item.priority ?? '—'}</span>
  <div>
    <strong>{item.title}</strong>
    {#if item.detail}<p class="muted small">{item.detail}</p>{/if}
  </div>
</div>

<style>
  .issue { display: flex; gap: 0.6rem; align-items: baseline; padding: 0.45rem 0; border-bottom: 1px solid var(--border); }
  .issue:last-child { border-bottom: none; }
  .issue p { margin: 0.2rem 0 0; }
</style>
