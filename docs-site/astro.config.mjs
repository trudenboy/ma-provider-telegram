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
			editLink: {
				baseUrl: 'https://github.com/trudenboy/ma-provider-telegram/edit/dev/docs-site/src/content/docs/',
			},
			social: [
				{ icon: 'github', label: 'GitHub', href: 'https://github.com/trudenboy/ma-provider-telegram' },
			],
			sidebar: [
				{ label: 'Home', slug: 'index' },
				{ label: 'Configuration', slug: 'configuration' },
				{ label: 'Features', autogenerate: { directory: 'features' } },
				{ label: 'Development', items: [
					{ label: 'Dev Environment', slug: 'development' },
					{ label: 'Docker', slug: 'dev-docker' },
					{ label: 'Testing', slug: 'testing' },
					{ label: 'Contributing', slug: 'contributing' },
					{ label: 'Incident Management', slug: 'incident-management' },
				] },
			],
		}),
	],
});
