// Очередь свайпов в chrome.storage.local: данные не теряются, если сервер
// не запущен или Chrome перезапустил service worker. Записи уходят на
// сервер по одной и по порядку.

// 1. Настройки
const SERVER_URL = 'http://127.0.0.1:8765/swipe';
const QUEUE_KEY = 'queue';
const FAILED_KEY = 'failed'; // записи, которые сервер отверг (4xx)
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

// 3. Отправка: сеть недоступна или 5xx — ждём следующей попытки,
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
      }
      await drop(record);
    }
  } finally {
    flushing = false;
  }
};

// 4. Подписки
chrome.runtime.onMessage.addListener((message) => {
  if (message?.type !== 'swipe') return;
  mutate(QUEUE_KEY, (queue) => [...queue, message.record])
    .then(flush)
    .catch((error) => console.warn('[swipe-logger] не в очереди', error));
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === RETRY_ALARM) flush();
});

chrome.alarms.create(RETRY_ALARM, { periodInMinutes: RETRY_PERIOD_MINUTES });
