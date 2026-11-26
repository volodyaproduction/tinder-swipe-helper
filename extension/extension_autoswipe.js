// Кнопки, по которым модель свайпает текущую анкету: одно нажатие — одно
// действие, сама она ничего не листает.
// «Фильтр» (F): слабую анкету модель пропускает (✕), на сильной ничего не
// делает — решаешь ты. Часть слабых тоже отдаёт тебе (жребий): на них
// модель учится видеть свои ошибки.
// «Автомат» (A): модель сама ставит лайк сильной или ✕ слабой.
// Берёт recsCache и photoOwners из extension_content.js.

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
  filter: '✕ слабой, иначе решаешь ты',
  auto: 'сам ♥ или ✕',
};
const MODE_HINTS = { // подсказка при наведении на кнопку
  filter: 'Одно нажатие — одна анкета. Слабую модель пропускает сама, '
    + 'сильную решаешь ты. Изредка отдаёт тебе и слабую — для обучения',
  auto: 'Одно нажатие — одна анкета. Модель сама ставит лайк или ✕',
};
const SWIPE_KEYS = {
  like: { key: 'ArrowRight', keyCode: 39 },
  pass: { key: 'ArrowLeft', keyCode: 37 },
};
const PANEL_ID = 'swipe-logger-modes';
const SCORE_STATUS_MS = 500; // готова ли оценка анкеты на экране
const SCORING = 'считаю оценку'; // статус с колёсиком
const READY = 'оценка готова';
const SPIN_STYLE_ID = 'swipe-logger-spin';

// 2. Состояние
const scores = new Map(); // user_id → Promise<{ score, threshold, model }>
const scored = new Map(); // user_id → готовый скор (для записи свайпа)
const exploreDraws = new Map(); // user_id → отдать ли слабую анкету тебе
const pressedMode = new Map(); // user_id → какую кнопку нажимали на анкете
let modelSwipe = null; // user_id, который сейчас свайпает модель
let modelPressedAt = 0; // когда модель нажала стрелку
let userInputAt = 0; // когда ты сам нажал клавишу или кликнул
let busy = false; // модель выполняет нажатие
let swipeWaiters = [];
let note = null; // { userId, text } — итог нажатия, пока анкета на экране

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// 3. Скор: запрос на сервер через background, заранее для каждой анкеты
const requestScore = (userId, rec, page) => {
  const request = chrome.runtime.sendMessage({ type: 'score', rec, page })
    .catch(() => null)
    .then((result) => {
      if (result) scored.set(userId, result);
      else scores.delete(userId); // при следующем запросе — новая попытка
      return result;
    });
  scores.set(userId, request);
  return request;
};

function scoreRecs(source, recs) {
  if (!SCORED_SOURCE_RE.test(source)) return;
  for (const rec of recs) {
    const userId = rec.user._id;
    if (!scores.has(userId) && !scored.has(userId)) {
      requestScore(userId, rec, location.pathname);
    }
  }
}

const scoreOf = (userId) => {
  if (scored.has(userId)) return scored.get(userId);
  const cached = recsCache.get(userId);
  const request = scores.get(userId)
    ?? (cached && requestScore(userId, cached.rec, location.pathname));
  if (!request) return null;
  return Promise.race([request, sleep(WAIT_SCORE_MS).then(() => null)]);
};

// 4. Свайпы: content сообщает о каждом
function takeInference(userId) {
  const result = scored.get(userId);
  // Свайп модели, только если ты сам ничего не нажимал после неё: иначе
  // свайп мог быть твоим, пока модель ждала ответа Tinder
  let by = exploreDraws.get(userId) ? 'explore' : 'user';
  if (modelSwipe === userId) {
    if (userInputAt < modelPressedAt) by = 'model';
    modelSwipe = null;
  }
  const mode = pressedMode.get(userId) ?? null;
  scores.delete(userId);
  scored.delete(userId);
  exploreDraws.delete(userId);
  pressedMode.delete(userId);
  return {
    by, // кто решил: user, model, explore (слабая анкета отдана тебе)
    mode, // какую кнопку нажимали на анкете: filter, auto или null
    score: result?.score ?? null,
    threshold: result?.threshold ?? null,
    model: result?.model ?? null,
    ...(by === 'explore' && { explore_rate: EXPLORE_RATE }),
  };
}

function notifySwipe(userId) {
  const waiters = swipeWaiters;
  swipeWaiters = [];
  waiters.forEach((resolve) => resolve(userId));
}

// Следующий свайп (user_id) или null, если истёк timeout
const nextSwipe = (timeout) => new Promise((resolve) => {
  swipeWaiters.push(resolve);
  setTimeout(() => resolve(null), timeout);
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
  // 5.1. Самое крупное видимое фото анкеты из ленты
  const photos = [...document.querySelectorAll(PHOTO_SELECTOR)]
    .filter(photoUserId)
    .map((element) => [element, element.getBoundingClientRect()])
    .filter(([, rect]) => rect.width > 0 && rect.height > 0);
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
  modelPressedAt = performance.now();
  document.body.dispatchEvent(new KeyboardEvent('keydown', init));
  document.body.dispatchEvent(new KeyboardEvent('keyup', init));
};

// 7. Нажатие кнопки: анкета → скор → свайп модели или «решай сам»
const act = async (mode) => {
  // 7.1. Анкета на экране и её скор (колёсико, пока считается)
  if (busy) return;
  const userId = currentCard();
  if (!userId) return showNote(null, 'не вижу анкету');
  busy = true;
  try {
    pressedMode.set(userId, mode);
    render(`${MODE_LABELS[mode]}: ${SCORING}`);
    const result = await scoreOf(userId);
    if (!result) return showNote(userId, 'нет оценки: сервер недоступен');
    if (currentCard() !== userId) return; // пока считали, свайпнул сам

    // 7.2. Фильтр отдаёт тебе сильную и по жребию слабую. Жребий один раз
    //      на анкету: повторное нажатие F его не перебрасывает
    const strong = result.score >= result.threshold;
    if (mode === 'filter' && !strong && !exploreDraws.has(userId)) {
      exploreDraws.set(userId, Math.random() < EXPLORE_RATE);
    }
    if (mode === 'filter' && (strong || exploreDraws.get(userId))) {
      return showNote(userId, 'решай сам');
    }

    // 7.3. Свайп модели: ждём, что Tinder его принял
    modelSwipe = userId;
    pressSwipe(mode === 'auto' && strong ? 'like' : 'pass');
    const swiped = await nextSwipe(WAIT_SWIPE_MS);
    if (swiped !== userId) {
      if (modelSwipe === userId) modelSwipe = null;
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
  const userId = currentCard();
  if (note && (note.userId === userId || note.userId === null)) {
    return note.text;
  }
  note = null;
  if (!userId) return '';
  if (scored.has(userId)) return READY;
  return scores.has(userId) ? SCORING : 'нет оценки';
}

// 9. Панель справа по центру, над зелёной плашкой: состояние и две
//    кнопки. Перерисовка только при изменении: панель обновляется
//    дважды в секунду, а пересозданная кнопка теряет начатый клик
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

let rendered = null;
const render = (text) => {
  if (rendered === text) return;
  rendered = text;
  let panel = document.getElementById(PANEL_ID);
  if (!panel) {
    panel = document.createElement('div');
    panel.id = PANEL_ID;
    Object.assign(panel.style, {
      position: 'fixed',
      right: '16px',
      top: '50%', // справа по центру, над зелёной плашкой
      transform: 'translateY(calc(-100% - 6px))',
      zIndex: '2147483646',
      display: 'flex',
      flexWrap: 'wrap',
      justifyContent: 'flex-end',
      gap: '8px',
      maxWidth: '260px',
      font: '16px sans-serif',
      color: '#fff',
    });
    document.documentElement.append(panel);
  }
  const buttons = Object.entries(MODE_KEYS).map(([code, name]) => {
    const button = document.createElement('button');
    const subtitle = document.createElement('div');
    subtitle.textContent = MODE_SUBTITLES[name];
    subtitle.style.font = '13px sans-serif';
    button.append(`${MODE_LABELS[name]} · ${code.slice(3)}`, subtitle);
    button.title = MODE_HINTS[name];
    button.tabIndex = -1;
    Object.assign(button.style, {
      flex: '1',
      padding: '6px 10px',
      border: 'none',
      borderRadius: '8px',
      cursor: 'pointer',
      color: '#fff',
      font: 'bold 16px sans-serif',
      background: 'rgba(60, 60, 60, 0.9)',
    });
    // Без фокуса: иначе Enter (суперлайк) нажал бы эту кнопку
    button.addEventListener('mousedown', (event) => event.preventDefault());
    button.addEventListener('click', () => act(name));
    return button;
  });

  // Колёсико, пока считается оценка
  const label = document.createElement('div');
  Object.assign(label.style, {
    flexBasis: '100%',
    display: 'flex',
    gap: '6px',
    alignItems: 'center',
    justifyContent: 'center',
  });
  if (text.endsWith(SCORING)) label.append(spinner());
  label.append(`${text === READY ? '✓ ' : ''}${text}`);
  panel.replaceChildren(...(text ? [label] : []), ...buttons);
};

setInterval(() => {
  if (!busy) render(status());
}, SCORE_STATUS_MS);

// 10. Клавиши: только настоящие нажатия и не при наборе текста. Любое
//     твоё нажатие или клик, кроме самих F, A и кнопок панели, запоминаем
//     для пометки свайпа (раздел 4)
const markUserInput = (event) => {
  if (!event.isTrusted || MODE_KEYS[event.code]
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
  if (MODE_KEYS[event.code]) act(MODE_KEYS[event.code]);
});

render('');
