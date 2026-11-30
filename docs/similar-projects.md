# Похожие проекты: автосвайперы без честных метрик

Самые популярные open-source проекты с моделью на свайпах (звёзды на ноябрь 2026). Все свайпают вместо тебя. Метрики, если есть, — accuracy, но метрика плохая она высокая даже у модели, которая ставит дизлайки всем. ROC-AUC и PR-AUC не публикует никто.

**[crockpotveggies/tinderbox](https://github.com/crockpotveggies/tinderbox) ★1937**  
Десктоп-клиент Tinder с автосвайпом и ботом-перепиской, заброшен. Модель — Eigenfaces по лицам твоих лайков, без нейросетей. Метрик нет. Готовой модели нет, своя строится прямо в приложении по твоим свайпам.

**[frederikme/TinderBotz](https://github.com/frederikme/TinderBotz) ★708**  
Selenium-бот и скрапер анкет. Модели нет, свайпает по правилам.

**[jeffmli/TinderAutomation](https://github.com/jeffmli/TinderAutomation) ★647**  
Статья-эксперимент: автосвайп по своему вкусу. Модель — VGG19 (transfer learning) на ~3000 вырезанных лицах. Accuracy 73 % (у нас 78,80 %), precision 59 % при recall 44,61 %. 

> У нас при Precision@~44,74 % равен примерно 20,48 %. Но у автора лайков в датасете ~20 %, у нас ~4 %: при впятеро меньшей доле лайков precision ниже ожидаемо.

В репозитории есть готовая модель автора (`model_V3.h5`, 85 МБ) и Jupyter-ноутбук для обучения своей (`Tinder_CNN_Implementation.ipynb`).

**[joelbarmettlerUZH/auto-tinder](https://github.com/joelbarmettlerUZH/auto-tinder) ★570**  
Туториал: размечаешь фото кликами мыши и дообучаешь на них InceptionV3 — готовую сеть с ImageNet, у которой переобучается только последний слой. Accuracy ~80 %. Есть готовая модель автора (`retrained_graph.pb`) и скрипты разметки и обучения своей.

**[hfreire/get-me-a-date](https://github.com/hfreire/get-me-a-date) ★329**  
Docker-сервис автосвайпа для Tinder, Happn и Mint. Модель — облачный AWS Rekognition, учится на твоих матчах. Метрик нет. Готовой модели нет и обучения как такового тоже: лица твоих матчей складываются в базу Rekognition, и лайк ставится, если средняя похожесть лиц новой анкеты на них выше порога.

**[philipperemy/Deep-Learning-Tinder](https://github.com/philipperemy/Deep-Learning-Tinder) ★279**  
Бот на «привлекательность» вообще, а не на твой личный вкус. Модель — CNN на Caffe, 151 тыс. фото из Tinder и Instagram. Метрик нет. Ни весов, ни кода обучения в репозитории нет: модель надо обучить самому в NVIDIA DIGITS.

**[cjekel/tindetheus](https://github.com/cjekel/tindetheus) ★88**  
Ближе всех к нам: модель на своих лайках. FaceNet-эмбеддинги лиц, среднее по анкете + LogReg. Accuracy ~75 % на 8500 анкетах, у нас 78,80 % ([блог автора](http://jekel.me/2018/Using-facenet-to-automatically-like-new-tinder-profiles/)). Готовой модели нет: FaceNet скачивается готовый, LogReg обучается на твоих свайпах.
