"""Polite web fetching: one request at a time per shop, a pause between requests,
robots.txt respected, and a clear User-Agent so shops can see who is reading."""
import logging
import random
import time
import urllib.robotparser
from urllib.parse import urlparse

import requests

log = logging.getLogger(__name__)

USER_AGENT = (
    "Mozilla/5.0 (compatible; techdeal-price-bot/1.0; once-a-day price comparison; "
    "+https://techdeal.ge)"
)


class Fetcher:
    def __init__(self, delay: float = 1.5, timeout: float = 30.0, respect_robots: bool = True):
        self.delay = delay
        self.timeout = timeout
        self.respect_robots = respect_robots
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Accept-Language": "en,ka;q=0.8",
        })
        self._last = 0.0
        self._robots: dict[str, urllib.robotparser.RobotFileParser | None] = {}
        self.requests_made = 0
        self.blocked = 0  # requests refused by a bot-protection page

    def _allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        p = urlparse(url)
        root = f"{p.scheme}://{p.netloc}"
        if root not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = self.session.get(root + "/robots.txt", timeout=self.timeout)
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
                self._robots[root] = rp
            except requests.RequestException:
                self._robots[root] = None  # can't read robots.txt: treat as allowed
        rp = self._robots[root]
        return True if rp is None else rp.can_fetch(USER_AGENT, url)

    def _wait(self):
        gap = self.delay + random.uniform(0, self.delay / 2)
        sleep = self._last + gap - time.monotonic()
        if sleep > 0:
            time.sleep(sleep)
        self._last = time.monotonic()

    def get(self, url: str, *, json: bool = False, retries: int = 2):
        """Returns text (or parsed JSON), or None when the page can't be read."""
        if not self._allowed(url):
            log.warning("robots.txt does not allow %s, skipped", url)
            return None
        for attempt in range(retries + 1):
            self._wait()
            self.requests_made += 1
            try:
                r = self.session.get(url, timeout=self.timeout)
            except requests.RequestException as e:
                log.warning("GET %s failed: %s", url, e)
                continue
            if r.status_code == 200:
                if json:
                    try:
                        return r.json()
                    except ValueError:
                        log.warning("GET %s: not JSON", url)
                        return None
                r.encoding = r.encoding if r.encoding and r.encoding.lower() != "iso-8859-1" else "utf-8"
                return r.text
            if r.status_code in (404, 410):
                return None
            if r.status_code in (403, 503) and ("Just a moment" in r.text[:3000] or "cf-mitigated" in r.headers):
                self.blocked += 1
                log.warning("GET %s: the shop's bot protection (Cloudflare) refused the request", url)
                return None
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                time.sleep(10 * (attempt + 1))
                continue
            log.warning("GET %s -> HTTP %s", url, r.status_code)
            return None
        return None
