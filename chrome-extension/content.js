// Мост между страницей и background: хранит анкеты из ленты, следит за
// поведением на текущей карточке и при свайпе собирает полную запись.
// recsCache и photoOwners читает autoswipe.js (у content scripts
// общая область видимости), а он отдаёт сюда scoreRecs, takeInference и
// notifySwipe.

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

// 4. Сообщения от inject.js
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
    // Скор заранее, пока анкеты не на экране. Ошибка кнопок модели не
    // должна мешать журналу
    try {
      scoreRecs(source, recs);
    } catch (error) {
      console.warn('[swipe-logger] скор не запрошен', error);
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
    let inference = null; // кто решил и скор; без них свайп всё равно пишем
    try {
      inference = takeInference(userId);
    } catch (error) {
      console.warn('[swipe-logger] нет пометки модели', error);
    }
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
      inference,
      rec: cached?.rec ?? null,
    };
    try {
      chrome.runtime.sendMessage({ type: 'swipe', record })
        .catch(showDisconnected);
    } catch {
      showDisconnected();
    }
    try {
      notifySwipe(userId); // кнопка модели ждёт, что Tinder принял свайп
    } catch (error) {
      console.warn('[swipe-logger]', error);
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
const SAVED_ID = 'swipe-logger-saved';

// Плашка создаётся один раз, содержимое заполняет вызывающий
const showBanner = (id, background) => {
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
  return banner;
};

const hideBanner = (id) => document.getElementById(id)?.remove();

// 5.1. Оранжевая: команда запуска, которую сообщил сервер в прошлый раз
//      (до первого запуска — из README), и значок копирования
const DEFAULT_COMMAND = 'source .venv/bin/activate && python server/main.py';
const COPIED_SHOW_MS = 1500;
const ICON_ATTRS =
  'width="18" height="18" viewBox="0 0 24 24" fill="none" '
  + 'stroke="currentColor" stroke-width="2" stroke-linecap="round" '
  + 'stroke-linejoin="round"';
const COPY_ICON = `<svg ${ICON_ATTRS}><rect x="9" y="9" width="13" `
  + 'height="13" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 '
  + '2-2h9a2 2 0 0 1 2 2v1"/></svg>';
const COPIED_ICON = `<svg ${ICON_ATTRS}><path d="M20 6 9 17l-5-5"/></svg>`;

const copyButton = (command) => {
  const button = document.createElement('button');
  button.title = 'Скопировать';
  button.innerHTML = COPY_ICON;
  Object.assign(button.style, {
    marginLeft: '8px',
    padding: '4px',
    verticalAlign: 'middle',
    background: 'none',
    border: 'none',
    color: '#fff',
    cursor: 'pointer',
  });
  button.addEventListener('click', async () => {
    button.blur(); // пробел и Enter снова уходят Tinder, а не кнопке
    await navigator.clipboard.writeText(command);
    button.innerHTML = COPIED_ICON;
    setTimeout(() => {
      button.innerHTML = COPY_ICON;
    }, COPIED_SHOW_MS);
  });
  return button;
};

const showServerDown = (queued, command = DEFAULT_COMMAND) => {
  const banner = showBanner(SERVER_DOWN_ID, '#e67700');
  // Каждые 3 с перерисовка сбросила бы галочку «скопировано»
  const state = `${queued}|${command}`;
  if (banner.dataset.state === state) return;
  banner.dataset.state = state;
  const code = document.createElement('code');
  code.textContent = command;
  code.style.font = '16px monospace';
  banner.replaceChildren(
    `Сервер не запущен (127.0.0.1:8765) — свайпы ждут в очереди: ${queued}.`,
    document.createElement('br'),
    'Команда для запуска в терминале: ',
    code,
    copyButton(command),
  );
};

// 6. Тост справа по центру, под кнопками режимов: сервер сохранил
//    свайп — «время · анкета · действие», плавно появляется и гаснет.
//    Новый свайп заменяет текст и перезапускает таймер
const LAST_SAVED_KEY = 'last_saved'; // пишет background.js
const TOAST_SHOW_MS = 1500;
const TOAST_COLORS = {
  like: 'rgba(26, 127, 55, 0.9)',
  superlike: 'rgba(26, 127, 55, 0.9)',
  pass: 'rgba(80, 80, 80, 0.9)',
};
let toastTimer;

const showToast = (saved) => {
  let toast = document.getElementById(SAVED_ID);
  if (!toast) {
    toast = document.createElement('div');
    toast.id = SAVED_ID;
    Object.assign(toast.style, {
      position: 'fixed',
      right: '16px',
      top: 'calc(50% + 6px)', // справа по центру, под кнопками режимов
      width: '200px', // как у панели кнопок над ней
      boxSizing: 'border-box',
      zIndex: '2147483646',
      padding: '8px 12px',
      borderRadius: '8px',
      color: '#fff',
      font: '16px sans-serif',
      opacity: '0',
      transition: 'opacity 0.3s',
      pointerEvents: 'none', // клики проходят сквозь тост
    });
    document.documentElement.append(toast);
    // Браузер фиксирует opacity 0 до показа, иначе первый тост без плавности
    toast.getBoundingClientRect();
  }
  const time = new Date(saved.ts).toLocaleTimeString('ru');
  toast.textContent = `${time} · ${saved.folder} ${saved.action}`;
  toast.style.background = TOAST_COLORS[saved.action] ?? TOAST_COLORS.pass;
  toast.style.opacity = '1';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.style.opacity = '0';
  }, TOAST_SHOW_MS);
};

chrome.storage.onChanged.addListener((changes, area) => {
  const saved = changes[LAST_SAVED_KEY]?.newValue;
  if (area === 'local' && saved) showToast(saved);
});

function showDisconnected() {
  clearInterval(statusTimer);
  hideBanner(SERVER_DOWN_ID);
  hideBanner(SAVED_ID);
  showBanner(DISCONNECTED_ID, '#d00').textContent =
    'Swipe Logger отключён — свайпы НЕ сохраняются. Обнови вкладку (Cmd+R)';
}

// 7. Раз в несколько секунд: жива ли связь с расширением и сервер
const checkStatus = async () => {
  if (!chrome.runtime?.id) return showDisconnected();
  try {
    const { serverUp, queued, hasModel, command } =
      await chrome.runtime.sendMessage({ type: 'ping' });
    // Сервер молчит — кнопки модели остаются как были (autoswipe.js)
    if (hasModel !== null) setModelReady(hasModel);
    if (serverUp) return hideBanner(SERVER_DOWN_ID);
    hideBanner(SAVED_ID);
    showServerDown(queued, command);
  } catch {
    if (!chrome.runtime?.id) showDisconnected();
  }
};

const statusTimer = setInterval(checkStatus, STATUS_CHECK_MS);
checkStatus();
