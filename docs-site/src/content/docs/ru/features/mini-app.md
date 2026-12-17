---
title: Музыка в Mini App
description: Как перенести очередь, слушать на телефоне, подключиться к вечеринке и разместить приложение у себя.
---

Откройте меню бота или отправьте `/start` и нажмите **Open Music Assistant**. Если кнопки нет, проверьте режим командой `/status`. В режиме [«Только чат-бот»](/ma-provider-telegram/ru/configuration/) управление остаётся в чате.

## Перенесите музыку в другую комнату

Нажмите на имя плеера, чтобы выбрать колонку для управления. Чтобы перенести **текущую очередь**, откройте **Queue → Transfer** и выберите доступную колонку. Во вкладке **Search** можно запустить найденный трек или добавить его в очередь.

<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.8rem;align-items:start">
<a href="/ma-provider-telegram/screenshots/miniapp-player.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/miniapp-player.png" alt="Экран плеера с перемоткой и громкостью" loading="lazy" width="780" height="1688" style="width:100%;height:auto;border-radius:12px" /></a>
<a href="/ma-provider-telegram/screenshots/miniapp-queue.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/miniapp-queue.png" alt="Очередь из пяти треков с кнопками Transfer и Clear" loading="lazy" width="780" height="1688" style="width:100%;height:auto;border-radius:12px" /></a>
</div>

## Слушайте на телефоне

Нажмите на наушники (**Listen Here**), чтобы подключить телефон как плеер Sendspin. В списке плееров ему можно дать имя. Для переноса музыки на телефон дождитесь, когда **This device** станет доступен, и перенесите очередь.

Экспериментальная настройка **Keep audio in background** по умолчанию выключена на каждом устройстве. Включите её в списке плееров или нажмите **BG: Off** в верхней полосе. При блокировке экрана Telegram или система всё равно могут приостановить звук. Воспроизведение на отдельной колонке может продолжаться после закрытия Mini App.

<div style="display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0.8rem;align-items:start">
<a href="/ma-provider-telegram/screenshots/miniapp-players.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/miniapp-players.png" alt="Выбор плеера и переключатель фонового звука" loading="lazy" width="780" height="1688" style="width:100%;height:auto;border-radius:12px" /></a>
<a href="/ma-provider-telegram/screenshots/miniapp-party.png" style="margin:0"><img src="/ma-provider-telegram/screenshots/miniapp-party.png" alt="Экран гостя с доступными заявками и пропусками" loading="lazy" width="780" height="1688" style="width:100%;height:auto;border-radius:12px" /></a>
</div>

*Выбор плеера и гостевой режим с примером лимитов. Нажмите на изображение для увеличения.*

## Присоединитесь к вечеринке

Откройте ссылку от организатора. Код даёт ограниченный гостевой доступ без добавления вашего Telegram ID в постоянный список. Если в MA активен плагин Party, закажите трек через **Request a Song** и откройте **Party Queue**. Верхняя полоса показывает остаток заявок, голосов за треки и пропусков. [Управление приглашениями](/ma-provider-telegram/ru/features/telegram-connect/).

## Самостоятельное размещение Mini App

1. Из корня репозитория выбранного релиза запустите `node docs-site/scripts/copy-miniapp.mjs`. Скрипт подготовит файлы для размещения вне сервера MA и подключит Telegram SDK.
2. Опубликуйте содержимое `docs-site/dist/app/` на своём HTTPS-сервере. Проверьте, что по адресу каталога, например `https://music.example.org/app/`, открывается `index.html`.
3. Включите Remote Access в MA. В мастере укажите адрес каталога без параметров и фрагмента. Оставьте согласие на GitHub Pages выключенным. MA сам добавит Remote ID.

Если своего хостинга нет, оставьте адрес пустым и явно разрешите загрузку с `trudenboy.github.io`. Код страницы может обновляться отдельно от провайдера и имеет доступ к данным входа Telegram (initData), Remote ID и токену MA с ролью USER. При повторном запуске мастера согласие нужно дать заново. В режиме «Авто» без выбранного хоста доступны прямой HTTPS или команды бота.
