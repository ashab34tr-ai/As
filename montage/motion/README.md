# Моушн-графика внутри кадра

Главное правило: графика живёт в сцене, а не лежит сверху. Рука проходит перед панелью, свет панели виден на столе,
быстрое движение смазано, как у камеры. Пример «поверх / внутри»: `primer/sravnenie.mp4`.

## Установка

    pip install numpy opencv-python-headless onnxruntime playwright

Нужен ещё ffmpeg. Браузер: `playwright install chromium` или свой через переменную `CHROME` (в облачной среде уже стоит).

## Три шага

    # 1. HTML-графика в кадры со смазом движения (странице нужна функция window.setT(секунды))
    python render_hud.py primer/slovo.html kadry --dur 3.4

    # 2. Что в кадре ближе графики. Сначала смотреть proverka.jpg: красное закроет графику собой
    python maska.py rolik.mp4 maska.mkv --start 1.5 --end 4.9 --depth glubina.mkv --preview proverka.jpg

    # не та глубина: меняем --plane без пересчёта, это секунды
    python maska.py rolik.mp4 maska.mkv --start 1.5 --end 4.9 --from-depth glubina.mkv --plane 0.26 --preview proverka.jpg

    # 3. Собрать
    python vkadr.py rolik.mp4 kadry itog.mp4 --mask maska.mkv --start 1.5 --audio

Титры, которые должны быть перед всем: `vkadr.py ... --front`.

## Границы

- Ролик нужен чистый, без уже вклеенной графики.
- Маску считать по одному плану, не через склейку: глубина выравнивается по предыдущему кадру.
- Глубина считается около 1,2 секунды на кадр на обычном процессоре. План на 3,4 секунды: две минуты.
- Проверено на одном плане (руки, очки, чашка, камера почти стоит). На быстрой камере не проверялось.

## Скачанные скиллы: `skills/`

Лежат без изменений, сами не включаются.

| Что | Откуда | Лицензия | Для чего берём |
|---|---|---|---|
| `cinetic-studio` | github.com/Leonxlnx/cinetic, 3f7836b | MIT | `scripts/fx.py`: 8 переходов. `scripts/tempo.py`: где ролик провисает |
| `motion-graphics` | github.com/Mort1d/motion-graphics-skills | MIT | ролик из кода под музыку: удары в бит, ускорения, `references/wow-library.md` |

    python skills/cinetic-studio/scripts/tempo.py rolik.mp4 --out pace.json --tail 1.2
    python skills/cinetic-studio/scripts/fx_preview.py --movie perehody.mp4 --width 960

`motion-graphics` прочитан, но не запускался.

**Стиль наш, не их.** Cinetic требует тонкий спокойный шрифт и одну строку по центру: это для презентаций программ.
У нас главнее «Лёд» (Manrope ExtraBold, строчные, ледяной ключ) и «пульт ИИ-режиссёра».

Модель глубины Depth Anything V2 Small: Apache 2.0, для клиентских роликов можно. MatAnyone 2 не берём: только некоммерческое использование.
