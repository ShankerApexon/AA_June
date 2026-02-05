import { Page } from '@playwright/test';
import { PageLocators } from '../locators/PageLocators';

export class ApplicationPage {
    private page: Page;

    constructor(page: Page) {
        this.page = page;
    }

    async navigateToHomePage(): Promise<void> {
        await this.page.goto('https://www.geeksforgeeks.org/');
    }

    async clickSignIn(): Promise<void> {
        await Promise.all([
            this.page.waitForNavigation({ url: /login/ }), // Wait for navigation to a URL containing 'login'
            this.page.click(PageLocators.signInButton)
        ]);
    }

    async navigateToCourses(): Promise<void> {
        await this.page.click(PageLocators.coursesTab);
    }

    async navigateToTutorials(): Promise<void> {
        await this.page.click(PageLocators.tutorialsTab);
    }

    async navigateToPractice(): Promise<void> {
        await this.page.click(PageLocators.practiceTab);
    }

    async navigateToJobs(): Promise<void> {
        await this.page.click(PageLocators.jobsTab);
    }

    async navigateToDSA(): Promise<void> {
        await this.page.click(PageLocators.dsaLink);
    }

    async navigateToPracticeProblems(): Promise<void> {
        await this.page.click(PageLocators.practiceProblemsLink);
    }

    async navigateToJava(): Promise<void> {
        await this.page.click(PageLocators.javaLink);
    }

    async navigateToPython(): Promise<void> {
        await this.page.click(PageLocators.pythonLink);
    }

    async clickExploreNow(): Promise<void> {
        await this.page.click(PageLocators.exploreNowButton);
    }

    async clickViewMore(): Promise<void> {
        await this.page.click(PageLocators.viewMoreButton);
    }

    async navigateToDataStructureAndAlgorithms(): Promise<void> {
        await this.page.click(PageLocators.dataStructureAndAlgorithmsLink);
    }

    async navigateToAiMlDataScience(): Promise<void> {
        await this.page.click(PageLocators.aiMlDataScienceLink);
    }

    async navigateToSystemDesign(): Promise<void> {
        await this.page.click(PageLocators.systemDesignLink);
    }

    async navigateToDevOps(): Promise<void> {
        await this.page.click(PageLocators.devOpsLink);
    }

    async navigateToProgrammingLanguages(): Promise<void> {
        await this.page.click(PageLocators.programmingLanguagesLink);
    }

    async navigateToCSSubjects(): Promise<void> {
        await this.page.click(PageLocators.csSubjectsLink);
    }

    async navigateToInterviewPreparation(): Promise<void> {
        await this.page.click(PageLocators.interviewPreparationLink);
    }

    async navigateToDatabases(): Promise<void> {
        await this.page.click(PageLocators.databasesLink);
    }

    async navigateToSoftwareTools(): Promise<void> {
        await this.page.click(PageLocators.softwareToolsLink);
    }

    async navigateToAboutUs(): Promise<void> {
        await this.page.click(PageLocators.aboutUsLink);
    }

    async navigateToPrivacyPolicy(): Promise<void> {
        await this.page.click(PageLocators.privacyPolicyLink);
    }

    async navigateToContactUs(): Promise<void> {
        await this.page.click(PageLocators.contactUsLink);
    }

    async navigateToCorporateSolution(): Promise<void> {
        await this.page.click(PageLocators.corporateSolutionLink);
    }

    async navigateToCampusTrainingProgram(): Promise<void> {
        await this.page.click(PageLocators.campusTrainingProgramLink);
    }

    async navigateToPOTD(): Promise<void> {
        await this.page.click(PageLocators.potdLink);
    }

    async navigateToConnect(): Promise<void> {
        await this.page.click(PageLocators.connectLink);
    }

    async navigateToBlogs(): Promise<void> {
        await this.page.click(PageLocators.blogsLink);
    }

    async navigateToOfflineCenters(): Promise<void> {
        await this.page.click(PageLocators.offlineCentersLink);
    }

    async navigateToNoida(): Promise<void> {
        await this.page.click(PageLocators.noidaLink);
    }

    async navigateToBengaluru(): Promise<void> {
        await this.page.click(PageLocators.bengaluruLink);
    }

    async navigateToPune(): Promise<void> {
        await this.page.click(PageLocators.puneLink);
    }

    async navigateToHyderabad(): Promise<void> {
        await this.page.click(PageLocators.hyderabadLink);
    }

    async navigateToKolkata(): Promise<void> {
        await this.page.click(PageLocators.kolkataLink);
    }

    async navigateToPreparationCorner(): Promise<void> {
        await this.page.click(PageLocators.preparationCornerLink);
    }

    async navigateToInterviewCorner(): Promise<void> {
        await this.page.click(PageLocators.interviewCornerLink);
    }

    async navigateToAptitude(): Promise<void> {
        await this.page.click(PageLocators.aptitudeLink);
    }

    async navigateToPuzzles(): Promise<void> {
        await this.page.click(PageLocators.puzzlesLink);
    }
}