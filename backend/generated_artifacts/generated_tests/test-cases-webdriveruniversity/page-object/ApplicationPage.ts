import { Page } from '@playwright/test';
import { PageLocators } from '../locators/PageLocators';

export class ApplicationPage {
    private page: Page;

    constructor(page: Page) {
        this.page = page;
    }

    async navigateTo(url: string): Promise<void> {
        await this.page.goto(url);
    }

    async verifyForbiddenHeader(): Promise<boolean> {
        try {
            return await this.page.isVisible(PageLocators.forbiddenHeader);
        } catch (error) {
            console.error('Error verifying forbidden header:', error);
            return false;
        }
    }

    async verifyForbiddenMessage(): Promise<boolean> {
        try {
            return await this.page.isVisible(PageLocators.forbiddenMessage);
        } catch (error) {
            console.error('Error verifying forbidden message:', error);
            return false;
        }
    }

    async verifyForbiddenParagraph(): Promise<boolean> {
        try {
            return await this.page.isVisible(PageLocators.forbiddenParagraph);
        } catch (error) {
            console.error('Error verifying forbidden paragraph:', error);
            return false;
        }
    }

    async checkViewportMeta(): Promise<boolean> {
        try {
            return await this.page.locator(PageLocators.viewportMeta).count() > 0;
        } catch (error) {
            console.error('Error checking viewport meta tag:', error);
            return false;
        }
    }

    async checkRobotsMeta(): Promise<boolean> {
        try {
            return await this.page.locator(PageLocators.robotsMeta).count() > 0;
        } catch (error) {
            console.error('Error checking robots meta tag:', error);
            return false;
        }
    }

    async isContainerVisible(): Promise<boolean> {
        try {
            return await this.page.isVisible(PageLocators.container);
        } catch (error) {
            console.error('Error verifying container visibility:', error);
            return false;
        }
    }
}