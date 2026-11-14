// Мост между страницей и background: хранит анкеты из ленты, следит за
// поведением на текущей карточке и при свайпе собирает полную запись.

// 1. Состояние
const MESSAGE_SOURCE = 'tinder-swipe-logger';
const recsCache = new Map(); // user_id → { source, rec }
const photoOwners = new Map(); // путь картинки → { userId, n }
const viewedPhotos = new Map(); // user_id → номер самого дальнего фото

// Текущая карточка: время показа без учёта свёрнутой вкладки
let cardShownAt = performance.now();
let hiddenSince = document.hidden ? cardShownAt : null;
let hiddenMs = 0;
let profileOpened = false;

// 2. Все варианты картинок фото (оригинал, превью) → номер фото
const photoPaths = (rec) => rec.user.photos?.flatMap((photo, i) => [
  photo.url,
  ...(photo.processedFiles ?? []).map((file) => file.url),
  ...(photo.assets ?? []).map((asset) => asset.url),
].filter(Boolean).map((url) => [new URL(url).pathname, i + 1])) ?? [];

const forgetUser = (userId) => {
  const cached = recsCache.get(userId);
  if (cached) {
    for (const [path] of photoPaths(cached.rec)) photoOwners.delete(path);
  }
  recsCache.delete(userId);
  viewedPhotos.delete(userId);
};

// 3. Время на карточке: от прошлого свайпа (или загрузки страницы)
document.addEventListener('visibilitychange', () => {
  const now = performance.now();
  if (document.hidden) {
    hiddenSince = now;
  } else if (hiddenSince !== null) {
    hiddenMs += now - hiddenSince;
    hiddenSince = null;
  }
});

const takeBehavior = (userId, page) => {
  const now = performance.now();
  const hidden = hiddenMs + (hiddenSince !== null ? now - hiddenSince : 0);
  const behavior = {
    view_ms: Math.round(now - cardShownAt - hidden),
    photos_viewed: viewedPhotos.get(userId) ?? 1,
    // В Explore адрес при раскрытии профиля не меняется: признак неизвестен
    profile_opened: page.startsWith('/app/explore')
      ? null
      : profileOpened,
  };
  cardShownAt = now;
  hiddenSince = document.hidden ? now : null;
  hiddenMs = 0;
  profileOpened = false;
  return behavior;
};

// 4. Сообщения от extension_inject.js
const handlers = {
  // 4.1. Новая пачка анкет: перезаписываем по _id (лента повторяется)
  recs: ({ source, recs }) => {
    for (const rec of recs) {
      const userId = rec.user._id;
      recsCache.set(userId, { source, rec });
      for (const [path, n] of photoPaths(rec)) {
        photoOwners.set(path, { userId, n });
      }
    }
  },

  // 4.2. Загрузилась картинка: запоминаем самое дальнее фото анкеты
  photo: ({ path }) => {
    const owner = photoOwners.get(path);
    if (!owner) return;
    const viewed = viewedPhotos.get(owner.userId) ?? 1;
    viewedPhotos.set(owner.userId, Math.max(viewed, owner.n));
  },

  profile_open: () => {
    profileOpened = true;
  },

  // 4.3. Свайп: склеиваем с анкетой и поведением, отдаём в background
  swipe: ({ action, userId, page, request, response }) => {
    const cached = recsCache.get(userId);
    if (!cached) console.warn('[swipe-logger] анкеты нет в кэше:', userId);
    const behavior = takeBehavior(userId, page);
    forgetUser(userId);
    const record = {
      id: crypto.randomUUID(), // по нему отсеиваются повторные доставки
      ts: new Date().toISOString(),
      action,
      user_id: userId,
      source: cached?.source ?? null,
      page, // вкладка в момент свайпа: /app/recs, /app/explore/cl_…
      request,
      response,
      behavior,
      rec: cached?.rec ?? null,
    };
    try {
      chrome.runtime.sendMessage({ type: 'swipe', record })
        .catch(showDisconnected);
    } catch {
      showDisconnected();
    }
  },
};

window.addEventListener('message', (event) => {
  if (event.source !== window || event.data?.source !== MESSAGE_SOURCE) return;
  handlers[event.data.type]?.(event.data.payload);
});

// 5. Плашки поверх страницы. Красная: после ↻ в chrome://extensions старый
//    код на вкладке потерял связь, свайпы пропадают. Оранжевая: сервер не
//    запущен, свайпы ждут в очереди расширения
const STATUS_CHECK_MS = 3000;
const DISCONNECTED_ID = 'swipe-logger-disconnected';
const SERVER_DOWN_ID = 'swipe-logger-server-down';

const showBanner = (id, text, background) => {
  let banner = document.getElementById(id);
  if (!banner) {
    banner = document.createElement('div');
    banner.id = id;
    Object.assign(banner.style, {
      position: 'fixed',
      inset: '0 0 auto 0',
      zIndex: '2147483647',
      padding: '16px',
      background,
      color: '#fff',
      font: 'bold 18px sans-serif',
      textAlign: 'center',
    });
    document.documentElement.append(banner);
  }
  banner.textContent = text;
};

const hideBanner = (id) => document.getElementById(id)?.remove();

function showDisconnected() {
  clearInterval(statusTimer);
  hideBanner(SERVER_DOWN_ID);
  showBanner(
    DISCONNECTED_ID,
    'Swipe Logger отключён — свайпы НЕ сохраняются. Обнови вкладку (Cmd+R)',
    '#d00',
  );
}

// 6. Раз в несколько секунд: жива ли связь с расширением и сервер
const checkStatus = async () => {
  if (!chrome.runtime?.id) return showDisconnected();
  try {
    const { serverUp, queued } = await chrome.runtime.sendMessage({
      type: 'ping',
    });
    if (serverUp) return hideBanner(SERVER_DOWN_ID);
    showBanner(
      SERVER_DOWN_ID,
      `Сервер не запущен (127.0.0.1:8765) — свайпы ждут в очереди: ${queued}.`
        + ' Запусти server_main.py',
      '#e67700',
    );
  } catch {
    if (!chrome.runtime?.id) showDisconnected();
  }
};

const statusTimer = setInterval(checkStatus, STATUS_CHECK_MS);
checkStatus();
