// Очередь свайпов в chrome.storage.local: данные не теряются, если сервер
// не запущен или Chrome перезапустил service worker. Записи уходят на
// сервер по одной и по порядку.

// 1. Настройки
const SERVER_URL = 'http://127.0.0.1:8765/swipe';
const HEALTH_URL = 'http://127.0.0.1:8765/health';
const SCORE_URL = 'http://127.0.0.1:8765/score';
// Chrome держит не больше 6 соединений к серверу: если пачка анкет займёт
// все, /health не уложится в таймаут и вкладка решит, что сервер упал
const SCORE_PARALLEL = 2;
const SCORE_TIMEOUT_MS = 30000; // зависший запрос не держит слот вечно
const HEALTH_TIMEOUT_MS = 1500;
const QUEUE_KEY = 'queue';
const FAILED_KEY = 'failed'; // записи, которые сервер отверг (4xx)
const LAST_SAVED_KEY = 'last_saved'; // последний свайп для тоста на вкладке
const COMMAND_KEY = 'launch_command'; // как запускали сервер, для полосы
const RETRY_ALARM = 'flush-queue';
const RETRY_PERIOD_MINUTES = 0.5; // минимум, который разрешает Chrome

// 2. Изменения storage строго последовательны, но не ждут сеть:
//    новый свайп сохраняется сразу, даже пока идёт отправка
let storageChain = Promise.resolve();
const mutate = (key, change) => {
  const result = storageChain.then(async () => {
    const list = (await chrome.storage.local.get(key))[key] ?? [];
    await chrome.storage.local.set({ [key]: change(list) });
  });
  // Цепочка идёт дальше при ошибке, а вызывающий её видит
  storageChain = result.catch((error) => console.warn('[swipe-logger]', error));
  return result;
};
const peek = async () => {
  await storageChain;
  return (await chrome.storage.local.get(QUEUE_KEY))[QUEUE_KEY]?.[0];
};
const drop = (record) =>
  mutate(QUEUE_KEY, (queue) => queue.filter((r) => r.id !== record.id));

// 3. Сохранённый свайп для тоста на вкладке: вкладка следит за ключом
//    в storage. Повторная доставка (duplicate) тост не показывает
const rememberSaved = async (record, saved) => {
  if (!saved.folder) return;
  await chrome.storage.local.set({
    [LAST_SAVED_KEY]: {
      ts: record.ts,
      action: record.action,
      folder: saved.folder,
    },
  });
};

// 4. Отправка: сеть недоступна или 5xx — ждём следующей попытки,
//    4xx — запись битая, откладываем в failed и идём дальше
let flushing = false;
const flush = async () => {
  if (flushing) return;
  flushing = true;
  try {
    for (let record = await peek(); record; record = await peek()) {
      let response;
      try {
        response = await fetch(SERVER_URL, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(record),
        });
      } catch {
        return; // сервер не запущен
      }
      if (response.status >= 500) return;
      if (!response.ok) {
        console.warn('[swipe-logger] сервер отверг запись', response.status);
        await mutate(FAILED_KEY, (failed) => [...failed, record]);
      } else {
        const saved = await response.json().catch(() => ({}));
        await rememberSaved(record, saved);
      }
      await drop(record);
    }
  } finally {
    flushing = false;
  }
};

// 5. Состояние сервера: значок расширения (OK / число свайпов в очереди)
//    и ответ вкладке для оранжевой полосы и кнопок модели. Ожил сервер —
//    сразу досылаем очередь. hasModel = null: сервер молчит, неизвестно.
//    Команду запуска от живого сервера запоминаем: полоса покажет её,
//    когда сервер упадёт
const checkServer = async () => {
  let serverUp;
  let hasModel = null;
  try {
    const signal = AbortSignal.timeout(HEALTH_TIMEOUT_MS);
    const response = await fetch(HEALTH_URL, { signal });
    serverUp = response.ok;
    if (serverUp) {
      const health = await response.json().catch(() => ({}));
      hasModel = health.model === true;
      if (health.command) {
        await chrome.storage.local.set({ [COMMAND_KEY]: health.command });
      }
    }
  } catch {
    serverUp = false;
  }
  if (serverUp) flush();
  await storageChain;
  const queued =
    (await chrome.storage.local.get(QUEUE_KEY))[QUEUE_KEY]?.length ?? 0;
  await chrome.action.setBadgeText({
    text: serverUp ? 'OK' : String(queued || 'OFF'),
  });
  await chrome.action.setBadgeBackgroundColor({
    color: serverUp ? '#1a7f37' : '#e67700',
  });
  await chrome.action.setTitle({
    title: serverUp
      ? 'Сервер работает, свайпы сохраняются'
      : `Сервер не запущен, в очереди: ${queued}`,
  });
  const command = (await chrome.storage.local.get(COMMAND_KEY))[COMMAND_KEY];
  return { serverUp, queued, hasModel, command };
};

// 6. Скор анкеты для режимов фильтра и автомата; null — сервер или
//    модель недоступны. Не больше SCORE_PARALLEL запросов сразу, по
//    порядку: первые анкеты пачки оцениваются первыми
let scoreActive = 0;
const scoreQueue = [];
const acquireScore = () => {
  if (scoreActive < SCORE_PARALLEL) {
    scoreActive += 1;
    return Promise.resolve();
  }
  return new Promise((resolve) => scoreQueue.push(resolve));
};
// Освободившееся место сразу переходит следующему в очереди
const releaseScore = () => {
  const next = scoreQueue.shift();
  if (next) next();
  else scoreActive -= 1;
};

const score = async ({ rec }) => {
  await acquireScore();
  try {
    const response = await fetch(SCORE_URL, {
      signal: AbortSignal.timeout(SCORE_TIMEOUT_MS),
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ rec }),
    });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  } finally {
    releaseScore();
  }
};

// 7. Подписки
chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type === 'ping') {
    checkServer().then(sendResponse);
    return true; // ответ придёт асинхронно
  }
  if (message?.type === 'score') {
    score(message).then(sendResponse);
    return true;
  }
  if (message?.type !== 'swipe') return;
  mutate(QUEUE_KEY, (queue) => [...queue, message.record])
    .then(flush)
    .catch((error) => console.warn('[swipe-logger] не в очереди', error));
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === RETRY_ALARM) checkServer();
});

chrome.alarms.create(RETRY_ALARM, { periodInMinutes: RETRY_PERIOD_MINUTES });
