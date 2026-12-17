-- Expect: both tables rls = true; the view runs as the caller (security_invoker=on).
select c.relname, c.relrowsecurity as rls, c.reloptions
from pg_class c join pg_namespace n on n.oid = c.relnamespace
where n.nspname = 'public'
  and c.relname in ('watchlist_configs', 'user_prefs', 'watchlist_configs_no_notes');
