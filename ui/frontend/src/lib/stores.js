import { writable, get } from 'svelte/store';
import { api } from './api';

// The whole payload behind the five views (ledger + GitHub snapshot + plan +
// local hub docs), fetched once and shared by every page.
export const suite = writable(null);
export const suiteError = writable('');

export async function loadSuite(force = false) {
  if (get(suite) && !force) return;
  suiteError.set('');
  try {
    suite.set(await api.suite());
  } catch (e) {
    suiteError.set(e.message);
  }
}
