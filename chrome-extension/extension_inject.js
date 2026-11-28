// Работает в контексте страницы tinder.com (MAIN world): оборачивает
// window.fetch и пересылает в extension_content.js анкеты из ленты и
// свайпы, которые Tinder реально принял.
(() => {
  // 1. Настройки
  const DEBUG = false; // true — печатать в консоль все запросы к API
  const API_HOST = 'api.gotinder.com';
  const PHOTO_HOST = 'images-ssl.gotinder.com';
  const MESSAGE_SOURCE = 'tinder-swipe-logger';
  // /like/{id}, /pass/{id}, /like/{id}/super
  const SWIPE_PATH_RE = /^\/(like|pass)\/([^/]+)(\/super)?$/;

  const post = (type, payload) => window.postMessage(
    { source: MESSAGE_SOURCE, type, payload },
    location.origin,
  );

  const parseJson = (text) => {
    try {
      return JSON.parse(text);
    } catch {
      return null;
    }
  };

  // 2. Тело запроса свайпа. Request читаем до вызова fetch: потом он
  //    уже прочитан. Tinder шлёт тело строкой, Request — на всякий случай
  const readBody = async (input, init) => {
    const body = init?.body ?? (input instanceof Request ? input : null);
    if (typeof body === 'string') return parseJson(body);
    if (body instanceof Request) return parseJson(await body.clone().text());
    return null;
  };

  // 3. Ответ на свайп. Без суперлайков Tinder отвечает 200 с limit_exceeded
  const handleSwipe = async (swipe, page, bodyPromise, response) => {
    const [, kind, userId, superSuffix] = swipe;
    const body = await response.clone().json();
    if (body?.limit_exceeded) return;
    delete body['X-Padding'];
    post('swipe', {
      action: superSuffix ? 'superlike' : kind,
      userId,
      page,
      request: await bodyPromise,
      response: body,
    });
  };

  // 4. Анкеты: любой JSON с data.results[].user._id (лента, Explore)
  const handleRecs = async (url, response) => {
    const contentType = response.headers.get('content-type') || '';
    if (!contentType.includes('json')) return;
    const results = (await response.clone().json())?.data?.results;
    if (!Array.isArray(results)) return;
    const recs = results.filter((rec) => rec?.user?._id);
    if (recs.length) post('recs', { source: url.pathname, recs });
  };

  // 5. Поведение. Фото со 2-го и дальше сайт качает только при
  //    пролистывании, поэтому загрузка картинки означает её просмотр
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) {
      const url = new URL(entry.name);
      if (url.host === PHOTO_HOST) post('photo', { path: url.pathname });
    }
  }).observe({ type: 'resource' });

  // Раскрытие профиля меняет адрес на …/profile
  navigation.addEventListener('currententrychange', () => {
    if (location.pathname.endsWith('/profile')) post('profile_open', {});
  });

  // 6. Обёртка fetch: страница получает ответ без задержек
  const warn = (error) => console.warn('[swipe-logger]', error);
  const originalFetch = window.fetch;
  window.fetch = async function (input, init) {
    let url;
    let method;
    let swipe;
    let bodyPromise;
    const page = location.pathname; // вкладка в момент свайпа
    try {
      url = new URL(input instanceof Request ? input.url : input,
        location.href);
      method = (init?.method || input?.method || 'GET').toUpperCase();
      swipe = url.host === API_HOST && method === 'POST'
        && url.pathname.match(SWIPE_PATH_RE);
      if (swipe) bodyPromise = readBody(input, init).catch(() => null);
    } catch (error) {
      warn(error);
    }

    const response = await originalFetch.apply(this, arguments);
    if (url?.host !== API_HOST) return response;
    if (DEBUG) {
      console.debug('[swipe-logger]', method, url.pathname, response.status);
    }
    if (!response.ok) return response;
    if (swipe) handleSwipe(swipe, page, bodyPromise, response).catch(warn);
    else if (method === 'GET') handleRecs(url, response).catch(warn);
    return response;
  };
})();
