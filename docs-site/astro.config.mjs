// @ts-check
import { defineConfig } from 'astro/config';
import starlight from '@astrojs/starlight';

// https://astro.build/config
export default defineConfig({
	site: 'https://trudenboy.github.io/ma-provider-telegram',
	base: '/ma-provider-telegram',
	integrations: [
		starlight({
			title: 'Telegram · MA Provider',
			locales: {
				root: { label: 'English', lang: 'en' },
				ru: { label: 'Русский', lang: 'ru' },
			},
			defaultLocale: 'root',
			editLink: {
				baseUrl: 'https://github.com/trudenboy/ma-provider-telegram/edit/dev/docs-site/src/content/docs/',
			},
			social: [
				{ icon: 'github', label: 'GitHub', href: 'https://github.com/trudenboy/ma-provider-telegram' },
			],
			sidebar: [
				{
					label: 'Getting Started',
					translations: { ru: 'Начало работы' },
					items: [
						{ label: 'Overview & Installation', translations: { ru: 'Обзор и установка' }, slug: 'index' },
						{ label: 'Quick Start', translations: { ru: 'Быстрый старт' }, slug: 'quick-start' },
						{ label: 'Configuration & Modes', translations: { ru: 'Настройка и режимы' }, slug: 'configuration' },
					],
				},
				{
					label: 'Features',
					translations: { ru: 'Возможности' },
					items: [
						{ label: 'Mini App Remote', translations: { ru: 'Mini App пульт' }, slug: 'features/mini-app' },
						{ label: 'Bot & Chat Controls', translations: { ru: 'Бот и команды в чате' }, slug: 'features/bot-commands' },
						{ label: 'Telegram Connect Page', translations: { ru: 'Страница Telegram Connect' }, slug: 'features/telegram-connect' },
						{ label: 'Roadmap', translations: { ru: 'Дорожная карта' }, slug: 'features/roadmap' },
					],
				},
				{
					label: 'Troubleshooting',
					translations: { ru: 'Решение проблем' },
					items: [
						{ label: 'Troubleshooting & Known Issues', translations: { ru: 'Решение проблем и ограничения' }, slug: 'known-issues' },
					],
				},
				{
					label: 'Development',
					translations: { ru: 'Разработка' },
					items: [
						{ label: 'Dev Environment', translations: { ru: 'Окружение разработки' }, slug: 'development' },
						{ label: 'Local Docker', translations: { ru: 'Локальный Docker' }, slug: 'dev-docker' },
						{ label: 'Testing & CI', translations: { ru: 'Тестирование и CI' }, slug: 'testing' },
						{ label: 'Contributing', translations: { ru: 'Участие в разработке' }, slug: 'contributing' },
						{ label: 'Incident Management', translations: { ru: 'Управление инцидентами' }, slug: 'incident-management' },
					],
				},
			],
		}),
	],
});
