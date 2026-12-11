"""If Supabase is unreachable (e.g. the free project was paused), the app keeps working on local files."""
import requests

from glowleaf import store


class DeadHttp:
    def __getattr__(self, name):
        def boom(*a, **kw):
            raise requests.ConnectionError("Name or service not known")
        return boom


def test_unreachable_supabase_falls_back_to_files(tmp_path):
    s = store.ResilientStore(store.SupabaseStore("https://gone.supabase.co", "k", http=DeadHttp()), tmp_path)
    s.put("campaigns", "c1", {"a": 1})
    assert s.kind == "file-fallback"
    assert s.get("campaigns", "c1") == {"a": 1}
    assert s.try_lease("c1") and not s.try_lease("c1")


def test_supabase_http_errors_are_not_swallowed(tmp_path):
    class Bad:
        def get(self, *a, **kw):
            r = requests.Response(); r.status_code = 500; r._content = b"boom"; return r
    s = store.ResilientStore(store.SupabaseStore("https://x.supabase.co", "k", http=Bad()), tmp_path)
    try:
        s.get("campaigns", "c1")
        assert False
    except RuntimeError:
        pass
    assert s.kind == "supabase"
