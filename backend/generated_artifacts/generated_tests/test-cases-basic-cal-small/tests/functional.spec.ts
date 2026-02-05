import { test, expect } from '../fixtures/test-fixtures';
import { ApplicationPage } from '../page-object/ApplicationPage';

test.describe('Calculator Application Tests', () => {

    let applicationPage: ApplicationPage;

    test.beforeEach(async ({ page }) => {
        applicationPage = new ApplicationPage(page);
        await page.goto('/'); // Start by navigating to the root URL
        await page.waitForLoadState('domcontentloaded'); // Ensure the page is fully loaded
    });

    test('Open the calculator application.', async ({ page }) => {
        await test.step('Verify the application opens successfully', async () => {
            const title = await page.title();
            expect(title).toBeTruthy(); // Check that the page has a title
        });
    });

    test('Navigate to the calculator page.', async ({ page }) => {
        await test.step('Navigate to the calculator page', async () => {
            await applicationPage.navigateTo('/calculator');
            const url = page.url();
            expect(url).toContain('/calculator'); // Verify the URL contains '/calculator'
        });
    });

    test('Enter the value "25" into the "First number" field.', async ({ page }) => {
        await test.step('Enter value into the first number field', async () => {
            await applicationPage.enterFirstNumber('25');
            const value = await page.inputValue(PageLocators.number1Field);
            expect(value).toBe('25'); // Verify the input value is correctly set
        });
    });

    test('Enter the value "15" into the "Second number" field.', async ({ page }) => {
        await test.step('Enter value into the second number field', async () => {
            await applicationPage.enterSecondNumber('15');
            const value = await page.inputValue(PageLocators.number2Field);
            expect(value).toBe('15'); // Verify the input value is correctly set
        });
    });

    test('Verify that both fields accept the numerical inputs without errors.', async ({ page }) => {
        await test.step('Verify no errors for numerical inputs', async () => {
            await applicationPage.enterFirstNumber('25');
            await applicationPage.enterSecondNumber('15');

            const errorMessage = await applicationPage.getErrorMessage();
            expect(errorMessage).toBeNull(); // Verify no error messages are displayed
        });
    });

});