# Правила Tinder

Сверено с [Terms of Use](https://policies.tinder.com/terms/intl/en/) (редакция от 5 марта 2026) и [Community Guidelines](https://policies.tinder.com/community-guidelines/intl/en/). Ссылки у цитат открывают правила с подсвеченной фразой (в Chrome). Это нарушение договора с Tinder, а не закона.

**Чем грозит.** Бан без возврата денег и без предупреждения, новый аккаунт после бана заводить нельзя.

> [«Tinder also reserves the right to review and, if appropriate, suspend, terminate, or ban your account without a refund»](https://policies.tinder.com/terms/intl/en/#:~:text=Tinder%20also%20reserves%20the%20right%20to%20review) — Terms of Use, разд. 9

> [«Create a new account after we suspend or terminate your account, unless you receive our express permission»](https://policies.tinder.com/terms/intl/en/#:~:text=Create%20a%20new%20account%20after%20we%20suspend) — Terms of Use, разд. 2c, п. 26

## Точно нарушает

**Стороннее ML-приложение, которое работает с Tinder.**

> [«Use or develop any third-party applications or services that directly interact with our Services … including but not limited to artificial intelligence or machine learning systems … without our written consent»](https://policies.tinder.com/terms/intl/en/#:~:text=Use%20or%20develop%20any%20third-party%20applications) — Terms of Use, разд. 2c, п. 22

**Сохраняет анкеты и фото других людей на диск.**

> [«While you will have access to Member Content, it is not yours and you may not copy or use Member Content for any purpose except as contemplated by these Terms.»](https://policies.tinder.com/terms/intl/en/#:~:text=While%20you%20will%20have%20access%20to%20Member%20Content) — Terms of Use, разд. 3b

**Автоматически собирает анкеты и свайпает.**

> [«Use any robot, crawler, site search/retrieval application, proxy or other manual or automatic device»](https://policies.tinder.com/terms/intl/en/#:~:text=Use%20any%20robot%2C%20crawler) — Terms of Use, разд. 2c, п. 16 (дальше в пункте: retrieve, index, data mine)

**Свайпает за тебя по модели.**

> [«Don't use third-party apps or other technology to unlock features or game the system.»](https://policies.tinder.com/community-guidelines/intl/en/#:~:text=third-party%20apps%20or%20other%20technology) — Community Guidelines, правило 12

## Нарушает с натяжкой

**Подменяет** `window.fetch` **и читает ответы API, которые запрашивает сам Tinder.** С натяжкой, потому что своих запросов к API нет: свайп — это имитация стрелок `←`/`→`, как с клавиатуры.

> [«Use, access, or publish the Tinder application programming interface without our written consent»](https://policies.tinder.com/terms/intl/en/#:~:text=Use%2C%20access%2C%20or%20publish%20the%20Tinder) — Terms of Use, разд. 2c, п. 23

**Добавляет на страницу Tinder панель с кнопками.** С натяжкой, потому что меняется только отображение страницы в твоём браузере, сам сервис не меняется.

> [«Modify, adapt, sublicense, translate, sell, reverse engineer, decipher, decompile or otherwise disassemble any portion of our Services»](https://policies.tinder.com/terms/intl/en/#:~:text=Modify%2C%20adapt%2C%20sublicense) — Terms of Use, разд. 2c, п. 21
