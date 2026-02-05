import { test, expect } from '../fixtures/test-fixtures';
import { ApplicationPage } from '../page-object/ApplicationPage';

test.describe('Application Page Functional Tests', () => {

    test.beforeEach(async ({ page }) => {
        await page.goto('/');
    });

    test('Verify homepage navigation and logo visibility', async ({ page }) => {
        const appPage = new ApplicationPage(page);

        await test.step('Navigate to homepage', async () => {
            await appPage.navigateToHomePage();
        });

        await test.step('Verify logo visibility', async () => {
            const isLogoVisible = await appPage.verifyLogoVisibility();
            expect(isLogoVisible).toBeTruthy();
        });
    });

    test('Search functionality test', async ({ page }) => {
        const appPage = new ApplicationPage(page);

        await test.step('Perform search operation', async () => {
            await appPage.search('Playwright');
        });

        await test.step('Verify page title contains search query', async () => {
            const pageTitle = await page.title();
            expect(pageTitle).toContain('Playwright');
        });
    });

    test('Toggle dark mode', async ({ page }) => {
        const appPage = new ApplicationPage(page);

        await test.step('Toggle dark mode', async () => {
            await appPage.toggleDarkMode();
        });

        await test.step('Verify dark mode toggle', async () => {
            const isDarkModeEnabled = await page.evaluate(() => {
                return document.body.classList.contains('dark-mode');
            });
            expect(isDarkModeEnabled).toBeTruthy();
        });
    });

    test('Verify footer visibility', async ({ page }) => {
        const appPage = new ApplicationPage(page);

        await test.step('Verify footer visibility', async () => {
            const isFooterVisible = await appPage.verifyFooterVisibility();
            expect(isFooterVisible).toBeTruthy();
        });
    });

    test('Sign in functionality test', async ({ page, authCredentials }) => {
        const appPage = new ApplicationPage(page);

        await test.step('Click on Sign In button', async () => {
            await appPage.signIn();
        });

        await test.step('Verify Sign In page title', async () => {
            const pageTitle = await page.title();
            expect(pageTitle).toContain('Sign In');
        });

        await test.step('Fill in credentials and submit', async () => {
            await page.fill('input[name="username"]', authCredentials.username);
            await page.fill('input[name="password"]', authCredentials.password);
            await page.click('button[type="submit"]');
        });

        await test.step('Verify successful login', async () => {
            const userProfileVisible = await page.isVisible('div.user-profile');
            expect(userProfileVisible).toBeTruthy();
        });
    });
});