import httpx
import pytest

from acf.http import PoliteClient, Robots, RobotsDisallowed, UnsafeURLError, check_url

HOSTS = frozenset({"www.example.co.nz"})


@pytest.mark.parametrize(
    "url",
    [
        "http://www.example.co.nz/car/1",
        "https://evil.example/car/1",
        "https://127.0.0.1/x",
        "https://[::1]/x",
        "https://user:pw@www.example.co.nz/",
        "https://www.example.co.nz:8443/",
        "file:///etc/passwd",
    ],
)
def test_unsafe_urls_rejected(url):
    with pytest.raises(UnsafeURLError):
        check_url(url, HOSTS)


def test_safe_url_ok():
    assert check_url("https://www.example.co.nz/car/1/x", HOSTS) == "www.example.co.nz"


def test_robots_wildcards_and_precedence():
    r = Robots("User-agent: *\nAllow: /\nDisallow: /a/*listing/\nDisallow: /*?vehicle=\nDisallow: /s/\nAllow: /s/ok$\n")
    assert r.allowed("/car/1/x")
    assert not r.allowed("/a/motors/listing/123")
    assert not r.allowed("/car/1?vehicle=2")
    assert not r.allowed("/s/search")
    assert r.allowed("/s/ok")
    assert not r.allowed("/s/ok/more")


def test_robots_specific_agent_group():
    r = Robots("User-agent: *\nDisallow: /\n\nUser-agent: AucklandSmartCarFinder\nAllow: /\n", "AucklandSmartCarFinder/1.0")
    assert r.allowed("/x")


def test_redirect_offsite_is_refused():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        return httpx.Response(302, headers={"location": "https://evil.example/"})

    c = PoliteClient(HOSTS, user_agent="t", transport=httpx.MockTransport(h), min_interval_s=0)
    with pytest.raises(UnsafeURLError):
        c.get("https://www.example.co.nz/car/1")


def test_robots_disallow_enforced_and_5xx_robots_blocks_all():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(503)
        return httpx.Response(200, text="ok")

    c = PoliteClient(HOSTS, user_agent="t", transport=httpx.MockTransport(h), min_interval_s=0)
    with pytest.raises(RobotsDisallowed, match="HTTP 503"):
        c.get("https://www.example.co.nz/car/1")


def test_unreachable_robots_blocks_with_clear_reason():
    def h(req):
        raise httpx.ConnectError("down", request=req)

    c = PoliteClient(HOSTS, user_agent="t", transport=httpx.MockTransport(h), min_interval_s=0)
    with pytest.raises(RobotsDisallowed, match="unreachable"):
        c.get("https://www.example.co.nz/car/1")


def test_throttle_waits_between_requests():
    waits = []
    t = [0.0]

    def h(req):
        return httpx.Response(200, text="")

    c = PoliteClient(
        HOSTS,
        user_agent="t",
        transport=httpx.MockTransport(h),
        min_interval_s=3,
        sleep=lambda s: waits.append(s),
        clock=lambda: t[0],
    )
    c.get("https://www.example.co.nz/a")
    c.get("https://www.example.co.nz/b")
    assert waits and all(abs(w - 3) < 1e-9 for w in waits)


def test_network_error_is_reported_not_raised():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="")
        raise httpx.ConnectError("down", request=req)

    c = PoliteClient(HOSTS, user_agent="t", transport=httpx.MockTransport(h), min_interval_s=0)
    r = c.get("https://www.example.co.nz/a")
    assert r.network_error and r.status is None


def test_interval_follows_crawl_delay_capped_at_30s():
    pages = {"/robots.txt": "User-agent: *\nCrawl-delay: 20\n"}
    t = httpx.MockTransport(lambda r: httpx.Response(200, text=pages.get(r.url.path, "ok")))
    c = PoliteClient({"slow.example"}, user_agent="t", transport=t, sleep=lambda s: None, min_interval_s=3)
    assert c.interval("slow.example") == 3  # robots.txt not read yet
    c.get("https://slow.example/a")
    assert c.interval("slow.example") == 20
    pages["/robots.txt"] = "User-agent: *\nCrawl-delay: 120\n"
    c2 = PoliteClient({"slower.example"}, user_agent="t", transport=t, sleep=lambda s: None)
    c2.get("https://slower.example/a")
    assert c2.interval("slower.example") == 30
