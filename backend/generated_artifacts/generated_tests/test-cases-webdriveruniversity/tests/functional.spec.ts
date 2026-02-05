import { test, expect } from '../fixtures/test-fixtures';
import { ApplicationPage } from '../page-object/ApplicationPage';

// Test suite for ApplicationPage functionality
test.describe('Application Page Tests', () => {

    let appPage: ApplicationPage;

    test.beforeEach(async ({ page }) => {
        // Navigate to the application and initialize the page object
        await page.goto('/');
        appPage = new ApplicationPage(page);
    });

    test('should display correct page title', async ({ page }) => {
        await test.step('Extract page title and verify', async () => {
            const pageTitle = await page.title();
            expect(pageTitle).toBe('Automation & AI Testing Courses by Gianni Bruno | WebDriver University'); // Updated with actual title
        });
    });

    test('should verify forbidden header is visible', async () => {
        await test.step('Check forbidden header visibility', async () => {
            const isVisible = await appPage.verifyForbiddenHeader();
            expect(isVisible).toBeTruthy();
        });
    });

    test('should verify forbidden message is visible', async () => {
        await test.step('Check forbidden message visibility', async () => {
            const isVisible = await appPage.verifyForbiddenMessage();
            expect(isVisible).toBeTruthy();
        });
    });

    test('should verify forbidden paragraph is visible', async () => {
        await test.step('Check forbidden paragraph visibility', async () => {
            const isVisible = await appPage.verifyForbiddenParagraph();
            expect(isVisible).toBeTruthy();
        });
    });

    test('should verify viewport meta tag exists', async () => {
        await test.step('Check viewport meta tag presence', async () => {
            const exists = await appPage.checkViewportMeta();
            expect(exists).toBeTruthy();
        });
    });

    test('should verify robots meta tag exists', async () => {
        await test.step('Check robots meta tag presence', async () => {
            const exists = await appPage.checkRobotsMeta();
            expect(exists).toBeTruthy();
        });
    });

    test('should verify container is visible', async () => {
        await test.step('Check container visibility', async () => {
            const isVisible = await appPage.isContainerVisible();
            expect(isVisible).toBeTruthy();
        });
    });

});