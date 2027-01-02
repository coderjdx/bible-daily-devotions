const CACHE_NAME = 'daily-devotions-v46';
const ASSETS_TO_CACHE = [
  './',
  './index.html',
  './manifest.json',
  './css/app.css',
  './js/app.js',
  './js/store.js',
  './js/bible-service.js',
  './js/alarm-service.js',
  './data/word_rolodex.json',
  './data/schedules/registry.json',
  './data/schedules/2026-11.json',
  './data/schedules/2026-12.json',
  './data/schedules/2027-01.json',
  './data/verses/2026-11.json',
  './data/verses/2026-12.json',
  './data/verses/2027-01.json',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/apple-touch-icon.png',
  './icons/favicon.png'
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(ASSETS_TO_CACHE);
    }).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keys) => {
      return Promise.all(
        keys.map((key) => {
          if (key !== CACHE_NAME && key !== 'helloao-api-cache') {
            return caches.delete(key);
          }
        })
      );
    }).then(() => self.clients.claim())
  );
});

// Listen for messages from client (e.g. skipWaiting, SHOW_NOTIFICATION)
self.addEventListener('message', (event) => {
  if (!event.data) return;
  if (event.data === 'SKIP_WAITING' || event.data.action === 'skipWaiting') {
    self.skipWaiting();
  } else if (event.data.type === 'SHOW_NOTIFICATION') {
    const title = event.data.title || 'Daily Devotions';
    const options = {
      body: event.data.body || '',
      icon: './icons/icon-192.png',
      badge: './icons/favicon.png',
      tag: event.data.tag || 'devotion-alert',
      data: { url: './' }
    };
    event.waitUntil(self.registration.showNotification(title, options));
  }
});

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);

  // For API calls to helloao.org, network first then cache
  if (url.hostname.includes('helloao.org')) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          if (response && response.status === 200) {
            const responseClone = response.clone();
            caches.open('helloao-api-cache').then((cache) => {
              cache.put(event.request, responseClone);
            });
          }
          return response;
        })
        .catch(() => {
          return caches.match(event.request);
        })
    );
    return;
  }

  // For HTML page navigation AND core app-shell JS/CSS/registry files:
  // network-first with cache fallback prevents split-version mismatches across deploys.
  const isCoreShellAsset =
    event.request.mode === 'navigate' ||
    event.request.destination === 'document' ||
    (url.origin === self.location.origin && (
      url.pathname.endsWith('.js') ||
      url.pathname.endsWith('.css') ||
      url.pathname.endsWith('/registry.json')
    ));

  if (isCoreShellAsset) {
    event.respondWith(
      fetch(event.request)
        .then((response) => {
          if (response && response.status === 200) {
            const responseClone = response.clone();
            caches.open(CACHE_NAME).then((cache) => {
              cache.put(event.request, responseClone);
            });
          }
          return response;
        })
        .catch(() => {
          return caches.match(event.request).then((cached) => {
            if (cached) return cached;
            if (event.request.mode === 'navigate' || event.request.destination === 'document') {
              return caches.match('./index.html') || caches.match('./');
            }
            return new Response('', { status: 503, statusText: 'Offline' });
          });
        })
    );
    return;
  }

  // Static heavy assets (verse bundles, icons, manifest): cache first, fallback to network
  event.respondWith(
    caches.match(event.request).then((cachedResponse) => {
      if (cachedResponse) {
        return cachedResponse;
      }
      return fetch(event.request).then((networkResponse) => {
        return networkResponse;
      });
    })
  );
});

// Listen for push notifications
self.addEventListener('push', (event) => {
  const data = event.data ? event.data.json() : {};
  const title = data.title || 'Daily Devotions';
  const options = {
    body: data.body || 'Your daily reading is ready. Spend time in God’s Word today.',
    icon: './icons/icon-192.png',
    badge: './icons/favicon.png',
    vibrate: [200, 100, 200],
    data: {
      url: data.url || './'
    }
  };
  event.waitUntil(self.registration.showNotification(title, options));
});

// Notification click
self.addEventListener('notificationclick', (event) => {
  event.notification.close();
  event.waitUntil(
    clients.matchAll({ type: 'window', includeUncontrolled: true }).then((windowClients) => {
      for (const client of windowClients) {
        try {
          if (new URL(client.url).origin === self.location.origin && 'focus' in client) {
            return client.focus();
          }
        } catch (e) {}
      }
      if (clients.openWindow) {
        return clients.openWindow('./');
      }
    })
  );
});
