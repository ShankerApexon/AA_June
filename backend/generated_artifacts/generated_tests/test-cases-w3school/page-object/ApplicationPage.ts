import { Page } from '@playwright/test';
import { PageLocators } from '../locators/PageLocators';

export class ApplicationPage {
    readonly page: Page;

    constructor(page: Page) {
        this.page = page;
    }

    async navigateToHomePage(): Promise<void> {
        await this.page.goto('https://www.w3schools.com/');
    }

    async clickTutorials(): Promise<void> {
        await this.page.click(PageLocators.navTutorialsButton);
    }

    async clickReferences(): Promise<void> {
        await this.page.click(PageLocators.navReferencesButton);
    }

    async clickExercises(): Promise<void> {
        await this.page.click(PageLocators.navExercisesButton);
    }

    async clickCertified(): Promise<void> {
        await this.page.click(PageLocators.navCertifiedButton);
    }

    async search(query: string): Promise<void> {
        await this.page.fill(PageLocators.searchInput, query);
        await this.page.click(PageLocators.searchSubmitButton);
        await this.page.waitForFunction(
            (expectedTitle) => document.title.includes(expectedTitle),
            query
        );
    }

    async signIn(): Promise<void> {
        await this.page.click(PageLocators.signInButton);
        await this.page.waitForFunction(
            () => document.title.includes('Sign In')
        );
    }

    async toggleDarkMode(): Promise<void> {
        await this.page.waitForSelector(PageLocators.darkModeToggle, { state: 'visible' });
        await this.page.click(PageLocators.darkModeToggle);
    }

    async filterTutorials(filterText: string): Promise<void> {
        await this.page.fill(PageLocators.filterTutorialsInput, filterText);
    }

    async filterReferences(filterText: string): Promise<void> {
        await this.page.fill(PageLocators.filterReferencesInput, filterText);
    }

    async filterExercises(filterText: string): Promise<void> {
        await this.page.fill(PageLocators.filterExercisesInput, filterText);
    }

    async verifyLogoVisibility(): Promise<boolean> {
        return await this.page.isVisible(PageLocators.w3Logo);
    }

    async verifyFooterVisibility(): Promise<boolean> {
        return await this.page.isVisible(PageLocators.footer);
    }
}