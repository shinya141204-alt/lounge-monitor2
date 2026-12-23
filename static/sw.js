// Service Worker — Supersedes aiseki-navi-v47 .. (all generations older than CACHE_NAME below; purged automatically on activate)
const CACHE_NAME = 'aiseki-navi-v150';
const SHELL_KEY = '/';
const LIVE_FRESH_TTL_MS = 45000;
const LIVE_MAX_STALE_MS = 600000; // Never serve live headcount HTML older than 10 minutes
const PREFETCH_DEDUP_MS = 25000;
const EDITORIAL_MAX_AGE_MS = 1200000;
// Upper bound for serving cached non-live HTML when the network is merely slow (timeout path): 1 hour
const NON_LIVE_TIMEOUT_MAX_AGE_MS = EDITORIAL_MAX_AGE_MS * 3;
const MAX_DYNAMIC_CACHE_ENTRIES = 65;

const FAST_NAV_PATHS = new Set([
  '/grooming',
  '/guide',
  '/privacy'
]);
const LIVE_SSR_EXACT = new Set([
  '/',
  '/concierge',
  '/for-women',
  '/areas',
  '/stats',
  '/stats/weekend-index',
  '/stats/year-end-2026',
  '/columns',
  '/oriental-lounge',
  '/ag',
  '/jis',
  '/asobibar'
]);
const LIVE_SSR_PREFIXES = [
  '/price-comparison',
  '/store/',
  '/area/',
  '/stats/monthly/'
];
const CORE_ASSETS = [
  '/static/style.css?v=20261222_2',
  '/static/calm.css?v=77',
  '/static/portal.css?v=26',
  '/static/guide.css?v=4',
  '/static/store_detail.css?v=8',
  '/static/app.js?v=20261223_1',
  '/static/cta_tracker.js?v=9',
  '/static/affiliate_config.js?v=18',
  '/static/manifest.json?v=3'
];
const CORE_ASSET_SET = new Set(CORE_ASSETS);
const OPTIONAL_EXTERNAL_ASSETS = [
  'https://fonts.googleapis.com/css2?family=Outfit:wght@400;600;700;800&display=swap'
];

function isStaffOrPrivateNoStore(resp) {
  if (!resp || !resp.headers) return false;
  if (resp.headers.get('X-Staff-View') === '1') return true;
  if (resp.headers.get('X-Robots-Tag') === 'noindex, nofollow') return true;
  const cc = (resp.headers.get('Cache-Control') || '').toLowerCase();
  return cc.includes('private') && cc.includes('no-store');
}

function isFastEditorialPath(pathname) {
  return FAST_NAV_PATHS.has(pathname) || pathname.startsWith('/guide/');
}

function isLiveSsrPath(pathname) {
  return LIVE_SSR_EXACT.has(pathname) || LIVE_SSR_PREFIXES.some((p) => pathname === p || pathname.startsWith(p));
}

function isProtectedAssetRequest(req) {
  try {
    const u = new URL(req.url);
    if (u.origin === self.location.origin) {
      return CORE_ASSET_SET.has(u.pathname + u.search);
    }
    return OPTIONAL_EXTERNAL_ASSETS.includes(req.url);
  } catch (e) {
    return false;
  }
}

async function trimDynamicCache(cache) {
  try {
    const keys = await cache.keys();
    const dynamicKeys = keys.filter((req) => !isProtectedAssetRequest(req));
    if (dynamicKeys.length <= MAX_DYNAMIC_CACHE_ENTRIES) return;
    const overflow = dynamicKeys.length - MAX_DYNAMIC_CACHE_ENTRIES;
    for (let i = 0; i < overflow; i++) {
      await cache.delete(dynamicKeys[i]);
    }
  } catch (e) {}
}

// Install: Refresh critical CSS/JS assets with cache:'reload' so updated calm.css/portal.css/app.js never stay stale
self.addEventListener('install', (event) => {
  self.skipWaiting();
  event.waitUntil(
    caches.open(CACHE_NAME).then(async (cache) => {
      await Promise.all(
        CORE_ASSETS.map(async (assetUrl) => {
          try {
            const resp = await fetch(assetUrl, { cache: 'no-cache', credentials: 'same-origin' });
            if (resp && resp.ok) {
              await cache.put(assetUrl, resp);
              return;
            }
          } catch (e) {}
          try {
            await cache.add(assetUrl);
          } catch (e2) {}
        })
      );
      for (const extUrl of OPTIONAL_EXTERNAL_ASSETS) {
        try {
          await cache.add(extUrl);
        } catch (e) {}
      }
    })
  );
});

// Activate: Immediately claim clients and purge old obsolete caches
self.addEventListener('activate', (event) => {
  event.waitUntil(
    Promise.all([
      self.clients.claim(),
      // Enable navigation preload if supported to eliminate Service Worker cold-start delay
      'navigationPreload' in self.registration ? self.registration.navigationPreload.enable() : Promise.resolve(),
      caches.keys().then((keys) => {
        return Promise.all(
          keys.map((key) => {
            if (key !== CACHE_NAME) {
              console.log('[SW] Deleting old cache:', key);
              return caches.delete(key);
            }
          })
        );
      })
    ])
  );
});

// Allow authenticated staff pages to purge cached public HTML (preventing stale ad-bearing pages)
self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'PURGE_HTML_CACHE') {
    event.waitUntil(
      caches.open(CACHE_NAME).then(async (cache) => {
        const keys = await cache.keys();
        await Promise.all(
          keys.map((req) => {
            try {
              const u = new URL(req.url);
              if (u.origin === self.location.origin && !u.pathname.startsWith('/static/')) {
                return cache.delete(req);
              }
            } catch (e) {}
            return Promise.resolve();
          })
        );
      }).catch(() => {})
    );
  }
});

function getCachedAgeMs(resp) {
  if (!resp || !resp.headers) return Infinity;
  const ts = Number(resp.headers.get('X-Sw-Stored-At') || 0);
  if (!ts || Number.isNaN(ts)) return Infinity;
  return Math.max(0, Date.now() - ts);
}

async function putHtmlWithTimestamp(cacheKey, resp) {
  if (!resp || !resp.ok || resp.redirected || isStaffOrPrivateNoStore(resp)) return;
  try {
    const body = await resp.clone().arrayBuffer();
    const headers = new Headers(resp.headers);
    headers.set('X-Sw-Stored-At', String(Date.now()));
    const stamped = new Response(body, {
      status: resp.status,
      statusText: resp.statusText,
      headers
    });
    const cache = await caches.open(CACHE_NAME);
    await cache.put(cacheKey, stamped);
    await trimDynamicCache(cache);
  } catch (e) {}
}

// Fetch the latest HTML (navigation preload first) and write to CacheStorage asynchronously without blocking UI response
function fetchAndCache(event, cacheKey, forceFresh, skipStore) {
  return (async () => {
    let preload = null;
    try {
      preload = event.preloadResponse ? await event.preloadResponse : null;
    } catch (e) {}
    const resp = preload || await fetch(event.request, forceFresh ? { cache: 'no-cache' } : undefined);
    if (!skipStore && resp && resp.ok && !resp.redirected && !isStaffOrPrivateNoStore(resp)) {
      const copy = resp.clone();
      event.waitUntil(putHtmlWithTimestamp(cacheKey, copy));
    }
    return resp;
  })();
}

function timeout(ms) {
  return new Promise((_, reject) => setTimeout(() => reject(new Error('timeout')), ms));
}

self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') {
    return;
  }

  // Bypass cross-origin requests (e.g. Google AdSense) except Google Fonts
  const reqUrl = new URL(event.request.url);
  if (reqUrl.origin !== self.location.origin && !reqUrl.hostname.includes('fonts.g')) {
    return;
  }

  // Always bypass Service Worker for staff monitor, non-contaminating staff_test probes, affiliate redirects, dynamic OGP/carousel images, and crawler metadata files
  if (
    reqUrl.searchParams.get('staff_test') === '1' ||
    reqUrl.pathname.startsWith('/staff') ||
    reqUrl.pathname === '/link' ||
    reqUrl.pathname.startsWith('/link/') ||
    reqUrl.pathname.startsWith('/ogp/') ||
    reqUrl.pathname === '/ads.txt' ||
    reqUrl.pathname === '/robots.txt' ||
    reqUrl.pathname === '/sitemap.xml' ||
    reqUrl.pathname === '/llms.txt' ||
    reqUrl.pathname === '/llms-full.txt' ||
    reqUrl.pathname === '/stats/monthly.csv'
  ) {
    return;
  }

  // Always fetch fresh data for API calls (never cache live rankings; return HTTP 503 when offline so clients never misread failure as 200 OK)
  if (reqUrl.pathname.startsWith('/api/')) {
    event.respondWith(
      fetch(event.request).catch(() => new Response(JSON.stringify({ error: "Offline", status: "offline" }), {
        status: 503,
        statusText: 'Service Unavailable',
        headers: { 'Content-Type': 'application/json' }
      }))
    );
    return;
  }

  // Background warm-prefetch from touchstart/pointerdown/idle (works on iOS Safari & Android Chrome)
  if (event.request.headers.get('X-Sw-Prefetch') === '1') {
    const pfKey = reqUrl.pathname + reqUrl.search;
    event.respondWith(
      (async () => {
        try {
          const activeCache = await caches.open(CACHE_NAME);
          const existing = await activeCache.match(pfKey);
          const maxDedupMs = isFastEditorialPath(reqUrl.pathname) ? EDITORIAL_MAX_AGE_MS : PREFETCH_DEDUP_MS;
          if (existing && getCachedAgeMs(existing) < maxDedupMs) {
            return new Response('', { status: 204 });
          }
          const resp = await fetch(pfKey, {
            cache: 'no-cache',
            credentials: 'same-origin',
            headers: { 'X-Sw-Prefetch': '1' }
          });
          await putHtmlWithTimestamp(pfKey, resp);
        } catch (e) {}
        return new Response('', { status: 204 });
      })()
    );
    return;
  }

  // Navigation requests (HTML page visits from bookmarks / home screen / in-site tabs)
  if (event.request.mode === 'navigate') {
    const cacheKey = reqUrl.pathname + reqUrl.search;
    const hasTrackingParam = reqUrl.searchParams.has('s') || reqUrl.searchParams.has('utm_source');

    // Static guide & editorial pages: bounded Stale-While-Revalidate (20 min freshness cap)
    if (isFastEditorialPath(reqUrl.pathname)) {
      const networkPromise = fetchAndCache(event, cacheKey, hasTrackingParam, hasTrackingParam);
      event.waitUntil(networkPromise.catch(() => {}));
      event.respondWith(
        (async () => {
          const activeCache = await caches.open(CACHE_NAME);
          const cached = await activeCache.match(cacheKey);
          if (!hasTrackingParam && cached && getCachedAgeMs(cached) < EDITORIAL_MAX_AGE_MS) {
            return cached;
          }
          try {
            return await networkPromise;
          } catch (e) {
            if (cached) return cached;
            const pathFallback = await activeCache.match(reqUrl.pathname);
            if (pathFallback) return pathFallback;
            throw e;
          }
        })()
      );
      return;
    }

    // Top page ("/") and live SSR pages (/for-women, /price-comparison, /store/*, /areas, /stats, /columns):
    // Match exact URL+query only (never serve default Shinjuku cache for ?area=umeda, nor skip ?s= inflow tracking)
    const isLiveSsr = isLiveSsrPath(reqUrl.pathname);
    const pageCacheKey = cacheKey;
    event.respondWith(
      (async () => {
        const activeCache = await caches.open(CACHE_NAME);
        const cachedFresh = await activeCache.match(pageCacheKey);
        if (!hasTrackingParam && cachedFresh && getCachedAgeMs(cachedFresh) < LIVE_FRESH_TTL_MS) {
          const bgPromise = fetchAndCache(event, pageCacheKey, isLiveSsr, false);
          event.waitUntil(bgPromise.catch(() => {}));
          return cachedFresh;
        }
        const networkPromise = fetchAndCache(event, pageCacheKey, isLiveSsr || hasTrackingParam, hasTrackingParam);
        event.waitUntil(networkPromise.catch(() => {}));
        try {
          return await Promise.race([networkPromise, timeout(isLiveSsr ? 1800 : 1200)]);
        } catch (e) {
          const cachedAge = cachedFresh ? getCachedAgeMs(cachedFresh) : Infinity;
          // Live SSR: ≤10min stale; non-live: ≤1h stale (prevents indefinitely old HTML on slow networks).
          // Older entries wait for the network; they remain an offline-only last resort below.
          const timeoutMaxAge = isLiveSsr ? LIVE_MAX_STALE_MS : NON_LIVE_TIMEOUT_MAX_AGE_MS;
          const canUseCachedOnTimeout = !hasTrackingParam && cachedFresh && cachedAge < timeoutMaxAge;
          if (canUseCachedOnTimeout) return cachedFresh;
          try {
            return await networkPromise;
          } catch (e2) {
            if (cachedFresh && (!isLiveSsr || cachedAge < LIVE_MAX_STALE_MS)) return cachedFresh;
            const fallback = await activeCache.match(reqUrl.pathname === '/' ? SHELL_KEY : reqUrl.pathname);
            if (fallback && (!isLiveSsr || getCachedAgeMs(fallback) < LIVE_MAX_STALE_MS)) return fallback;
            throw e2;
          }
        }
      })()
    );
    return;
  }

  // Stale-while-revalidate for static assets (guarantee valid Response even when offline and uncached)
  event.respondWith(
    caches.match(event.request).then((cachedResponse) => {
      const fetchPromise = fetch(event.request).then((networkResponse) => {
        if (networkResponse && networkResponse.status === 200 && !isStaffOrPrivateNoStore(networkResponse)) {
          const copy = networkResponse.clone();
          caches.open(CACHE_NAME).then(async (cache) => {
            await cache.put(event.request, copy);
            await trimDynamicCache(cache);
          }).catch(() => {});
        }
        return networkResponse;
      });

      if (cachedResponse) {
        fetchPromise.catch(() => {});
        return cachedResponse;
      }
      return fetchPromise.catch(() => Response.error());
    })
  );
});

// Web Push: Zero-cost background store condition-watch notifications
self.addEventListener('push', (event) => {
  let payload = {
    title: '相席ナビ｜狙い目条件のお知らせ',
    body: 'ウォッチ登録中の店舗が希望条件に到達しました。タップして現在の人数を確認できます。',
    url: '/?s=push_watch',
    tag: 'aiseki-watch-alert'
  };
  if (event.data) {
    try {
      const parsed = event.data.json();
      if (parsed && typeof parsed === 'object') {
        payload = Object.assign(payload, parsed);
      }
    } catch (e) {
      try {
        const rawText = event.data.text();
        if (rawText) payload.body = rawText.slice(0, 180);
      } catch (e2) {}
    }
  }
  event.waitUntil(
    self.registration.showNotification(String(payload.title || '相席ナビ'), {
      body: String(payload.body || ''),
      icon: '/static/icon-192.png?v=3',
      badge: '/static/icon-192.png?v=3',
      tag: String(payload.tag || 'aiseki-watch-alert'),
      renotify: true,
      data: { url: String(payload.url || '/?s=push_watch') }
    })
  );
});

self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  let targetPath = '/?s=push_watch';
  try {
    const rawUrl = (event.notification.data && event.notification.data.url) || '/?s=push_watch';
    const resolved = new URL(rawUrl, self.location.origin);
    if (resolved.origin === self.location.origin) {
      targetPath = resolved.pathname + resolved.search + resolved.hash;
    }
  } catch (e) {}

  event.waitUntil(
    self.clients.matchAll({ type: 'window', includeUncontrolled: true }).then((windowClients) => {
      for (const client of windowClients) {
        try {
          const cu = new URL(client.url);
          if (cu.origin === self.location.origin && 'focus' in client) {
            if ('navigate' in client) {
              return client.navigate(targetPath)
                .then((c) => (c && 'focus' in c ? c.focus() : client.focus()))
                .catch(() => (self.clients.openWindow ? self.clients.openWindow(targetPath) : client.focus()));
            }
            return client.focus();
          }
        } catch (e) {}
      }
      if (self.clients.openWindow) {
        return self.clients.openWindow(targetPath);
      }
      return Promise.resolve();
    })
  );
});
