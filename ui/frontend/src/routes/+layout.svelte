<script>
  import { page } from '$app/stores';
  import { api } from '$lib/api';
  import { suite, suiteError, loadSuite } from '$lib/stores';
  import '../app.css';

  let refreshing = false;

  $: active = (href) => ($page.url.pathname.startsWith(href) ? 'active' : '');
  $: snap = $suite?.snapshot;

  async function refresh() {
    refreshing = true;
    suiteError.set('');
    try {
      await api.refresh();
      await loadSuite(true);
    } catch (e) {
      suiteError.set(e.message);
    } finally {
      refreshing = false;
    }
  }
</script>

<nav>
  <a href="/lists" class="brand">git-suite</a>
  <div class="links">
    <a href="/lists" class={active('/lists')}>Lists</a>
    <a href="/hubs" class={active('/hubs')}>Hubs &amp; Satellites</a>
    <a href="/features" class={active('/features')}>Features</a>
    <a href="/distribute" class={active('/distribute')}>Distribute</a>
    <a href="/semantics" class={active('/semantics')}>Semantics</a>
    <a href="/suite" class={active('/suite')}>Domain Suite</a>
  </div>
  <span class="spacer"></span>
  {#if snap}
    <span class="user">
      <span>{snap.owned} owned · {snap.stars} stars · {snap.scanned_at?.slice(0, 16) ?? 'never scanned'}</span>
    </span>
  {/if}
  <button class="sm secondary" on:click={refresh} disabled={refreshing}>
    {refreshing ? 'Refreshing…' : 'Refresh GitHub'}
  </button>
</nav>

<main>
  {#if $suiteError}<div class="error-msg">{$suiteError}</div>{/if}
  <slot />
</main>
