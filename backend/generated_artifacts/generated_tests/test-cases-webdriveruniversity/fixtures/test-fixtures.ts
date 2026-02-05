import { test as baseTest, expect } from '@playwright/test';

// Extend base test to include authentication fixture
const test = baseTest.extend({
    auth: async ({ page }, use) => {
        // Perform login if credentials are provided
        const authUsername = process.env.AUTH_USERNAME || '{auth_username}';
        const authPassword = process.env.AUTH_PASSWORD || '{auth_password}';

        await page.goto('/login');
        await page.fill('input[name="username"]', authUsername);
        await page.fill('input[name="password"]', authPassword);
        await page.click('button[type="submit"]');

        // Wait for navigation or some indication of successful login
        await page.waitForNavigation();

        // Provide the page object to tests
        await use(page);
    }
});

export { test, expect };