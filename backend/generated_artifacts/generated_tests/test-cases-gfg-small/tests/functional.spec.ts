import { test, expect } from '../fixtures/test-fixtures';
import { ApplicationPage } from '../page-object/ApplicationPage';

test.describe('Application Functional Tests', () => {

    test.beforeEach(async ({ page }) => {
        await page.goto('/');
    });

    test('Launch the application.', async ({ page }) => {
        const applicationPage = new ApplicationPage(page);

        await test.step('Navigate to the home page', async () => {
            await applicationPage.navigateToHomePage();
        });

        await test.step('Verify the application launched successfully', async () => {
            const title = await page.title();
            expect(title).toBeTruthy(); // Ensure the page has a title
        });
    });

    test('Navigate to the login page.', async ({ page }) => {
        const applicationPage = new ApplicationPage(page);

        await test.step('Click on the Sign In button', async () => {
            await applicationPage.clickSignIn();
        });

        await test.step('Verify navigation to the login page', async () => {
            const url = page.url();
            expect(url).toContain('login'); // Ensure the URL contains 'login'
        });
    });

});