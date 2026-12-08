// Кнопки, по которым модель свайпает текущую анкету: одно нажатие — одно
// действие, сама она ничего не листает.
// Режимы под заголовком «Режим»:
// «Фильтр» (F): слабую анкету модель пропускает (✕), на сильной ничего не
// делает — решаешь ты. Часть слабых тоже отдаёт тебе (жребий): на них
// модель учится видеть свои ошибки.
// «Автомат» (A): модель сама ставит лайк сильной или ✕ слабой.
// «Размытие» (S): фото анкет скрыты, пока модель не решит, что решать тебе.
// Берёт recsCache и photoOwners из content.js.

// 1. Настройки
const SCORED_SOURCE_RE = /^\/v2\/(recs|explore)\//; // лента и Explore
const EXPLORE_RATE = 0.1; // доля слабых анкет, которые фильтр отдаёт тебе
const WAIT_SCORE_MS = 30000;
const WAIT_SWIPE_MS = 6000; // Tinder принял свайп модели
const PHOTO_HOST = 'images-ssl.gotinder.com';
const PHOTO_SELECTOR = `[style*="${PHOTO_HOST}"], img[src*="${PHOTO_HOST}"]`;
const MODE_KEYS = { KeyF: 'filter', KeyA: 'auto' };
const MODE_LABELS = { filter: 'Фильтр', auto: 'Автомат' };
const MODE_SUBTITLES = { // подпись под названием на кнопке
  filter: 'только дизлайкает',
  auto: 'и лайкает, и дизлайкает',
};
const MODE_HINTS = { // подсказка при наведении на кнопку
  filter: 'Одно нажатие — одна анкета. Слабую модель пропускает сама, '
    + 'сильную решаешь ты. Изредка отдаёт тебе и слабую — для обучения',
  auto: 'Одно нажатие — одна анкета. Модель лайкает сильные анкеты '
    + 'и дизлайкает слабые',
};
const SWIPE_KEYS = {
  like: { key: 'ArrowRight', keyCode: 39 },
  pass: { key: 'ArrowLeft', keyCode: 37 },
};
const PANEL_ID = 'swipe-logger-modes';
// Страницы, где листают анкеты: лента и Explore (в том числе категория).
// В сообщениях, матчах и профиле панель и клавиши не нужны
const SWIPE_PAGE_RE = /^\/app\/(recs|explore)(\/|$)/;
const SCORE_STATUS_MS = 500; // готова ли оценка анкеты на экране
const SCORING = 'считаю оценку'; // статус с колёсиком
const READY = 'оценка готова';
const COLLECTING = 'Сбор данных: модель ещё не обучена'; // без кнопок
const SPIN_STYLE_ID = 'swipe-logger-spin';
const PANEL_WIDTH = '200px'; // как у тоста под панелью
const PREVIOUS_SCORE_MS = 2500; // сколько виден скор прошлой анкеты
const CURTAIN_KEY = 'KeyS'; // размытие: фото скрыты, пока не нажал F или A
const CURTAIN_STORAGE_KEY = 'curtain'; // вкл/выкл, chrome.storage.local
const CURTAIN_BUTTON_ID = 'swipe-logger-curtain';
const CURTAIN_BLUR = '40px';
const BLUR_ATTR = 'data-swipe-logger-blur';
const CURTAIN_ATTR = 'data-swipe-logger-curtain'; // на <html>
// Клавиши Tinder, которые на закрытой анкете не действуют: свайпы (← → и
// Enter — суперлайк) и раскрытие профиля (↑)
const CURTAIN_BLOCKED_KEYS = new Set([
  'ArrowLeft', 'ArrowRight', 'ArrowUp', 'Enter',
]);

// 2. Состояние
const scores = new Map(); // user_id → Promise<{ score, threshold, model }>
const scored = new Map(); // user_id → готовый скор (для записи свайпа)
const exploreDraws = new Map(); // user_id → отдать ли слабую анкету тебе
const pressedMode = new Map(); // user_id → какую кнопку нажимали на анкете
const modeButtons = new Map(); // код клавиши → кнопка на панели
const modelPressed = new Map(); // user_id → когда модель нажала стрелку
let userInputAt = 0; // когда ты сам нажал клавишу или кликнул
let busy = false; // модель выполняет нажатие
let swipeWaiters = [];
let note = null; // { userId, text } — итог нажатия, пока анкета на экране
let curtain = false; // размытие действует (включено и модель есть)
let curtainWanted = false; // размытие включил ты, из chrome.storage.local
// Сервер загрузил модель (content.js, /health); null — сервер ещё не
// ответил, неизвестно: строка состояния пустая, кнопки скрыты
let modelReady = null;
const opened = new Set(); // user_id анкет, с которых снято размытие

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const onSwipePage = () => SWIPE_PAGE_RE.test(location.pathname);

// 3. Скор: запрос на сервер через background, заранее для каждой анкеты
const requestScore = (userId, rec) => {
  const request = chrome.runtime.sendMessage({ type: 'score', rec })
    .catch(() => null)
    .then((result) => {
      // Анкету уже свайпнули (или запросили заново) — ответ устарел
      if (scores.get(userId) !== request) return result;
      if (result) scored.set(userId, result);
      else scores.delete(userId); // при следующем запросе — новая попытка
      return result;
    });
  scores.set(userId, request);
  return request;
};

function scoreRecs(source, recs) {
  // Tinder мог отрисовать фото раньше, чем пришли их владельцы
  if (curtain) markPhotos();
  if (!SCORED_SOURCE_RE.test(source)) return;
  for (const rec of recs) {
    const userId = rec.user._id;
    if (!scores.has(userId) && !scored.has(userId)) {
      requestScore(userId, rec);
    }
  }
}

const scoreOf = (userId) => {
  if (scored.has(userId)) return scored.get(userId);
  const cached = recsCache.get(userId);
  const request = scores.get(userId)
    ?? (cached && requestScore(userId, cached.rec));
  if (!request) return null;
  return Promise.race([request, sleep(WAIT_SCORE_MS).then(() => null)]);
};

// 4. Свайпы: content сообщает о каждом
function takeInference(userId) {
  const result = scored.get(userId);
  // Модель нажимала стрелку на этой анкете: свайп её, если ты сам ничего
  // не нажимал после, иначе неясно чей (ambiguous, в обучение не идёт)
  let by = exploreDraws.get(userId) ? 'explore' : 'user';
  if (modelPressed.has(userId)) {
    by = userInputAt > modelPressed.get(userId) ? 'ambiguous' : 'model';
  }
  const mode = pressedMode.get(userId) ?? null;
  const hidden = curtain && !opened.has(userId);
  if (result) showPreviousScore(result);
  for (const map of [
    scores, scored, exploreDraws, pressedMode, modelPressed, opened,
  ]) {
    map.delete(userId);
  }
  return {
    by, // кто решил: user, model, explore (слабая отдана тебе), ambiguous
    mode, // какую кнопку нажимали на анкете: filter, auto или null
    score: result?.score ?? null,
    threshold: result?.threshold ?? null,
    model: result?.model ?? null,
    ...(by === 'explore' && { explore_rate: EXPLORE_RATE }),
    // Свайпнута с размытым фото (фото были скрыты): твой такой свайп —
    // решение вслепую, в обучение не идёт
    ...(hidden && { hidden }),
  };
}

function notifySwipe(userId) {
  const waiters = swipeWaiters;
  swipeWaiters = [];
  waiters.forEach((resolve) => resolve(userId));
}

// Следующий свайп (user_id) или null, если истёк timeout
const nextSwipe = (timeout) => new Promise((resolve) => {
  const done = (userId) => {
    swipeWaiters = swipeWaiters.filter((waiter) => waiter !== done);
    resolve(userId);
  };
  swipeWaiters.push(done);
  setTimeout(() => done(null), timeout);
});

// 5. Анкета на экране: элемент в центре фото — верхняя карточка стопки.
//    Ближайший его предок с фото из ленты — эта карточка
const photoUserId = (element) => {
  const url = element.tagName === 'IMG'
    ? element.src
    : element.style.backgroundImage.match(/url\("?(.*?)"?\)/)?.[1];
  try {
    return photoOwners.get(new URL(url).pathname)?.userId;
  } catch {
    return undefined;
  }
};

const currentCard = () => {
  // 5.1. Самое крупное фото анкеты из ленты с центром на экране
  const onScreen = (rect) => {
    const x = rect.left + rect.width / 2;
    const y = rect.top + rect.height / 2;
    return rect.width > 0 && x >= 0 && x < innerWidth
      && y >= 0 && y < innerHeight;
  };
  const photos = [...document.querySelectorAll(PHOTO_SELECTOR)]
    .filter(photoUserId)
    .map((element) => [element, element.getBoundingClientRect()])
    .filter(([, rect]) => onScreen(rect));
  if (!photos.length) return null;
  const [, rect] = photos.reduce((a, b) =>
    b[1].width * b[1].height > a[1].width * a[1].height ? b : a);

  // 5.2. Что сверху в его центре
  let node = document.elementFromPoint(
    rect.left + rect.width / 2, rect.top + rect.height / 2);
  for (; node; node = node.parentElement) {
    const inside = [...node.querySelectorAll(PHOTO_SELECTOR)];
    if (node.matches(PHOTO_SELECTOR)) inside.push(node);
    const users = new Set(inside.map(photoUserId).filter(Boolean));
    if (users.size === 1) return [...users][0];
    if (users.size > 1) return null; // попали не в карточку, а в стопку
  }
  return null;
};

// 6. Свайп от имени модели — как нажатие стрелки. Tinder свайпает на
//    отпускании клавиши (на нажатии только подсвечивает подсказку внизу)
const pressSwipe = (action) => {
  const { key, keyCode } = SWIPE_KEYS[action];
  const init = {
    key, code: key, keyCode, which: keyCode, bubbles: true, cancelable: true,
  };
  document.body.dispatchEvent(new KeyboardEvent('keydown', init));
  document.body.dispatchEvent(new KeyboardEvent('keyup', init));
};

// 7. Нажатие кнопки: анкета → скор → свайп модели или «решай сам»
const act = async (mode) => {
  // 7.1. Анкета на экране и её скор (колёсико, пока считается)
  if (busy || !onSwipePage()) return;
  const userId = currentCard();
  if (!userId) return showNote(null, 'не вижу анкету');
  busy = true;
  try {
    pressedMode.set(userId, mode);
    render(`${MODE_LABELS[mode]}: ${SCORING}`);
    const result = await scoreOf(userId);
    if (!result) {
      // Без оценки (сервер упал — тогда висит оранжевая полоса — или
      // модель не ответила) расширение только собирает свайпы
      if (currentCard() === userId) reveal(userId);
      return showNote(userId, 'нет оценки — решай сам');
    }
    // Пока считали, свайпнул сам или ушёл со страницы свайпа
    if (currentCard() !== userId || !onSwipePage()) return;

    // 7.2. Фильтр отдаёт тебе сильную и по жребию слабую (снимает с неё
    //      размытие). Жребий один раз на анкету: повторное нажатие F
    //      его не перебрасывает
    const strong = result.score >= result.threshold;
    if (mode === 'filter' && !strong && !exploreDraws.has(userId)) {
      exploreDraws.set(userId, Math.random() < EXPLORE_RATE);
    }
    if (mode === 'filter' && (strong || exploreDraws.get(userId))) {
      reveal(userId);
      return showNote(userId, 'решай сам');
    }

    // 7.3. Свайп модели: ждём, что Tinder его принял. Пометку не снимаем
    //      и при отказе: ответ Tinder может прийти позже
    modelPressed.set(userId, performance.now());
    pressSwipe(mode === 'auto' && strong ? 'like' : 'pass');
    const swiped = await nextSwipe(WAIT_SWIPE_MS);
    if (swiped !== userId) {
      return showNote(userId, swiped
        ? 'свайпнулась другая анкета'
        : 'Tinder не принял свайп (лимит или окно?)');
    }
  } finally {
    busy = false;
    render(status());
  }
};

// 8. Строка состояния над кнопками. Итог нажатия висит, пока анкета на
//    экране; иначе — готова ли оценка. Сам скор не показываем, чтобы он не
//    влиял на твоё решение, и по «решай сам» нельзя понять, сильная анкета
//    или слабая по жребию
const showNote = (userId, text) => {
  note = { userId, text };
};

function status() {
  if (modelReady === null) return '';
  if (!modelReady) return COLLECTING;
  const userId = currentCard();
  if (note?.userId === userId) return note.text;
  note = null;
  if (!userId) return '';
  if (scored.has(userId)) return READY;
  return scores.has(userId) ? SCORING : 'нет оценки';
}

// 9. Панель справа по центру, над тостом: состояние, кнопки
//    режимов и размытия
const spinner = () => {
  if (!document.getElementById(SPIN_STYLE_ID)) {
    const style = document.createElement('style');
    style.id = SPIN_STYLE_ID;
    style.textContent = `@keyframes ${SPIN_STYLE_ID} {`
      + ' to { transform: rotate(360deg); } }';
    document.documentElement.append(style);
  }
  const wheel = document.createElement('span');
  Object.assign(wheel.style, {
    width: '14px',
    height: '14px',
    border: '2px solid rgba(255, 255, 255, 0.3)',
    borderTopColor: '#fff',
    borderRadius: '50%',
    animation: `${SPIN_STYLE_ID} 0.8s linear infinite`,
  });
  return wheel;
};

// 9.1. Панель создаётся один раз: пересозданная кнопка теряла бы клик
const createPanel = () => {
  const panel = document.createElement('div');
  panel.id = PANEL_ID;
  Object.assign(panel.style, {
    position: 'fixed',
    right: '16px',
    top: '50%', // справа по центру, над тостом
    transform: 'translateY(calc(-100% - 6px))',
    zIndex: '2147483646',
    display: onSwipePage() ? 'flex' : 'none',
    flexDirection: 'column', // всё друг под другом
    gap: '8px',
    width: PANEL_WIDTH,
    font: '16px sans-serif',
    color: '#fff',
  });

  // Скор прошлой анкеты (ненадолго) и строка состояния над кнопками
  const [previous, label] = [0, 1].map(() => {
    const line = document.createElement('div');
    Object.assign(line.style, {
      gap: '6px',
      alignItems: 'center',
      justifyContent: 'center',
      textAlign: 'center',
    });
    return line;
  });
  previous.style.display = 'none';
  previous.style.opacity = '0.7';

  // 9.1.1. Общая разметка кнопок
  const makeButton = (title, subtitleText, hint, onClick) => {
    const button = document.createElement('button');
    const name = document.createElement('span');
    name.textContent = title;
    const subtitle = document.createElement('span');
    subtitle.textContent = subtitleText;
    subtitle.className = 'swipe-logger-button-subtitle';
    button.append(name, subtitle);
    button.type = 'button';
    button.title = hint;
    button.tabIndex = -1;
    // Без фокуса: иначе Enter (суперлайк) нажал бы эту кнопку
    button.addEventListener('mousedown', (event) => event.preventDefault());
    button.addEventListener('click', onClick);
    return button;
  };

  // 9.1.2. Кнопки режимов с буквами физических клавиш
  const modeTitle = document.createElement('div');
  modeTitle.textContent = 'Режим';
  Object.assign(modeTitle.style, {
    font: '13px sans-serif',
    opacity: '0.7',
    textAlign: 'center',
    marginBottom: '-4px',
  });
  const buttons = Object.entries(MODE_KEYS).map(([code, name]) => {
    const key = code.slice(3);
    const button = makeButton(MODE_LABELS[name], MODE_SUBTITLES[name], MODE_HINTS[name], () => act(name));
    button.className = 'swipe-logger-keycap';
    button.setAttribute('aria-keyshortcuts', key);

    const legend = document.createElement('kbd');
    legend.textContent = key;
    legend.setAttribute('aria-hidden', 'true');
    const face = document.createElement('span');
    face.className = 'swipe-logger-keycap-face';
    face.append(legend, ...button.childNodes);
    button.append(face);
    modeButtons.set(code, button);
    return button;
  });

  // 9.1.3. Размытие под кнопками режимов
  const curtainButton = makeButton(
    '', '', // название и подпись зависят от состояния размытия
    'Фото в ленте размыты. По F видны анкеты с высоким шансом '
      + 'лайка и изредка другие — для проверки модели.',
    toggleCurtain,
  );
  curtainButton.id = CURTAIN_BUTTON_ID;
  panel.append(previous, label, modeTitle, ...buttons, curtainButton);
  document.documentElement.append(panel);
  updateCurtainButton();
  showModelControls(panel);
  return panel;
};

// 9.1.4. Без модели кнопки режимов и размытия бесполезны: прячем их, над
//        тостом остаётся только строка «Сбор данных»
const showModelControls = (panel) => {
  for (const control of [...panel.children].slice(2)) {
    control.style.display = modelReady ? '' : 'none';
  }
};

// content.js: сервер ответил, есть ли модель. Размытие включаем, только
// когда модель есть, иначе фото размыты, а открыть их нечем
function setModelReady(ready) {
  if (ready === modelReady) return;
  modelReady = ready;
  const panel = document.getElementById(PANEL_ID);
  if (panel) showModelControls(panel);
  setCurtain(curtainWanted && ready);
  render(status());
}

// 9.2. Обновляется только строка состояния; колёсико — пока считается
let rendered = null;
const render = (text) => {
  let panel = document.getElementById(PANEL_ID);
  if (panel && rendered === text) return;
  rendered = text;
  panel ??= createPanel();
  const label = panel.children[1];
  label.style.display = text ? 'flex' : 'none';
  label.replaceChildren(
    ...(text.endsWith(SCORING) ? [spinner()] : []),
    `${text === READY ? '✓ ' : ''}${text}`,
  );
};

// 9.3. После свайпа ненадолго — скор этой анкеты: решение уже принято,
//      на него он не влияет
let previousTimer;
function showPreviousScore({ score, threshold }) {
  render(rendered ?? ''); // панель есть
  const previous = document.getElementById(PANEL_ID).firstChild;
  previous.textContent = `прошлая: ${(score * 100).toFixed(2)} %`
    + ` · порог ${(threshold * 100).toFixed(2)} %`;
  previous.style.display = 'block';
  clearTimeout(previousTimer);
  previousTimer = setTimeout(() => {
    previous.style.display = 'none';
  }, PREVIOUS_SCORE_MS);
}

// Tinder меняет страницы без перезагрузки, поэтому адрес проверяем
// вместе с состоянием
setInterval(() => {
  const panel = document.getElementById(PANEL_ID);
  if (panel) panel.style.display = onSwipePage() ? 'flex' : 'none';
  syncCurtainAttr();
  if (!busy) render(status());
}, SCORE_STATUS_MS);

// 10. Клавиши: только настоящие нажатия и не при наборе текста. Любое
//     твоё нажатие или клик, кроме самих F, A и кнопок панели, запоминаем
//     для пометки свайпа (раздел 4)
const markUserInput = (event) => {
  if (!event.isTrusted || MODE_KEYS[event.code] || event.code === CURTAIN_KEY
    || event.target.closest?.(`#${PANEL_ID}`)) return;
  userInputAt = performance.now();
};
document.addEventListener('pointerdown', markUserInput, true);
document.addEventListener('keydown', (event) => {
  markUserInput(event);
  const target = event.target;
  if (!event.isTrusted || event.repeat || event.ctrlKey || event.metaKey
    || event.altKey || target.isContentEditable
    || ['INPUT', 'TEXTAREA'].includes(target.tagName)) return;
  // Кнопки скрыты (нет модели или не страница свайпа) — клавиши тоже
  if (!modelReady || !onSwipePage()) return;
  const mode = MODE_KEYS[event.code];
  if (mode) {
    modeButtons.get(event.code)?.setAttribute('data-pressed', '');
    act(mode);
  }
  if (event.code === CURTAIN_KEY) toggleCurtain();
});

// Отпускание ловим и при смене фокуса внутри страницы; при уходе с вкладки
// keyup может не прийти вовсе.
window.addEventListener('keyup', (event) => {
  if (event.isTrusted) modeButtons.get(event.code)?.removeAttribute('data-pressed');
}, true);
window.addEventListener('blur', () => {
  for (const button of modeButtons.values()) button.removeAttribute('data-pressed');
});

// 11. Размытие: фото анкет из ленты размыты, пока ты не нажал F (или A).
//     Закрыты все анкеты, а не только слабые: иначе по открытой было бы
//     видно, что она сильная, и жребий explore перестал бы быть честным
const curtainStyle = document.createElement('style');
// Blur действует, только пока на <html> флаг размытия: выключенное
// размытие не оставит размытым фото, которое Tinder успел подменить
curtainStyle.textContent = `html[${CURTAIN_ATTR}] [${BLUR_ATTR}] {`
  + ` filter: blur(${CURTAIN_BLUR}) !important; }`;
document.documentElement.append(curtainStyle);

// 11.1. Пометка фото. Чужие картинки (аватарки мэтчей) не трогаем, а фото
//       уже свайпнутой анкеты (её нет в photoOwners) оставляем как есть,
//       чтобы оно не открылось, пока улетает
const markPhoto = (element) => {
  const userId = photoUserId(element);
  if (userId) element.toggleAttribute(BLUR_ATTR, !opened.has(userId));
};

const markPhotos = (root = document) => {
  if (root.matches?.(PHOTO_SELECTOR)) markPhoto(root);
  root.querySelectorAll?.(PHOTO_SELECTOR).forEach(markPhoto);
};

// 11.2. Новые фото помечаем сразу при вставке, до отрисовки: следующая
//       анкета в стопке не мелькает открытой. Наблюдаем, только пока
//       размытие включено
const photoObserver = new MutationObserver((mutations) => {
  for (const { type, target, addedNodes } of mutations) {
    if (type === 'childList') addedNodes.forEach((node) => markPhotos(node));
    else if (target.matches(PHOTO_SELECTOR)) markPhoto(target);
    else target.removeAttribute(BLUR_ATTR); // картинку подменили на чужую
  }
});

const reveal = (userId) => {
  opened.add(userId);
  markPhotos();
};

// 11.3. На закрытой анкете твои ← → Enter ↑ не доходят до Tinder: свайп
//       вслепую испортил бы метку. Слушатель на window в фазе захвата
//       срабатывает раньше Tinder; программные нажатия модели проходят.
//       Отпускание блокируем вслед за нажатием, даже если анкету уже
//       открыли: Tinder свайпает на отпускании
const heldKeys = new Set(); // заблокированные нажатия до отпускания
const stop = (event) => {
  event.preventDefault();
  event.stopImmediatePropagation();
};

window.addEventListener('keydown', (event) => {
  const target = event.target;
  if (!curtain || !onSwipePage() || !event.isTrusted
    || !CURTAIN_BLOCKED_KEYS.has(event.key)
    || event.ctrlKey || event.metaKey || event.altKey
    || target.isContentEditable
    || ['INPUT', 'TEXTAREA'].includes(target.tagName)) return;
  const userId = currentCard();
  if (!userId || opened.has(userId)) return;
  stop(event);
  heldKeys.add(event.key);
  showNote(userId, 'сначала F или A');
}, true);

window.addEventListener('keyup', (event) => {
  if (event.isTrusted && heldKeys.delete(event.key)) stop(event);
}, true);

// 11.4. Включение: кнопка или S, состояние переживает перезагрузку
function updateCurtainButton() {
  const button = document.getElementById(CURTAIN_BUTTON_ID);
  if (!button) return;
  const [title, subtitle] = button.children;
  title.textContent = `Размытие: ${curtain ? 'вкл' : 'выкл'}`
    + ` · ${CURTAIN_KEY.slice(3)}`;
  subtitle.textContent = curtain
    ? 'По F покажет фото анкет с высоким шансом лайка'
    : 'Размывает фото в ленте';
  button.style.background = curtain
    ? 'rgba(26, 127, 55, 0.9)'
    : 'rgba(60, 60, 60, 0.9)';
}

// Флаг размытия на <html> только на страницах свайпа: в сообщениях и
// матчах фото не размыты, а панели с кнопкой S там нет
function syncCurtainAttr() {
  document.documentElement.toggleAttribute(
    CURTAIN_ATTR, curtain && onSwipePage());
}

const setCurtain = (on) => {
  curtain = on;
  syncCurtainAttr();
  if (on) {
    markPhotos();
    photoObserver.observe(document.documentElement, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['style', 'src'],
    });
  } else {
    photoObserver.disconnect();
  }
  updateCurtainButton();
};

function toggleCurtain() {
  curtainWanted = !curtain;
  setCurtain(curtainWanted);
  chrome.storage.local.set({ [CURTAIN_STORAGE_KEY]: curtainWanted })
    .catch((error) => console.warn('[swipe-logger] размытие', error));
}

chrome.storage.local.get(CURTAIN_STORAGE_KEY)
  .then((stored) => {
    curtainWanted = stored[CURTAIN_STORAGE_KEY] === true;
    setCurtain(curtainWanted && modelReady === true);
  })
  .catch((error) => console.warn('[swipe-logger] размытие', error));

render('');
