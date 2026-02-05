import { Page } from '@playwright/test';
import { PageLocators } from '../locators/PageLocators';

export class ApplicationPage {
    private page: Page;

    constructor(page: Page) {
        this.page = page;
    }

    async navigateTo(url: string): Promise<void> {
        await this.page.goto(url);
        await this.page.waitForLoadState('domcontentloaded'); // Ensure the page is fully loaded
    }

    async selectBuild(build: string): Promise<void> {
        await this.page.selectOption(PageLocators.selectBuildDropdown, build);
    }

    async enterFirstNumber(number: string): Promise<void> {
        await this.page.waitForSelector(PageLocators.number1Field, { state: 'visible' }); // Explicit wait for visibility
        await this.page.fill(PageLocators.number1Field, number);
    }

    async enterSecondNumber(number: string): Promise<void> {
        await this.page.waitForSelector(PageLocators.number2Field, { state: 'visible' }); // Explicit wait for visibility
        await this.page.fill(PageLocators.number2Field, number);
    }

    async selectOperation(operation: string): Promise<void> {
        await this.page.selectOption(PageLocators.operationDropdown, operation);
    }

    async clickCalculate(): Promise<void> {
        await this.page.click(PageLocators.calculateButton);
    }

    async getResult(): Promise<string> {
        return await this.page.textContent(PageLocators.resultField);
    }

    async clearForm(): Promise<void> {
        await this.page.click(PageLocators.clearButton);
    }

    async getErrorMessage(): Promise<string | null> {
        return await this.page.textContent(PageLocators.errorMessageField);
    }
}