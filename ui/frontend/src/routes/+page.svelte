<script>
  import { onMount } from 'svelte';
  import { goto } from '$app/navigation';
  onMount(() => goto('/lists', { replaceState: true }));
</script>

<p class="loading">Loading…</p>
