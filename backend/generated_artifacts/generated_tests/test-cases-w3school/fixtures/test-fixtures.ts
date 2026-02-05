import { test as baseTest, expect } from '@playwright/test';

// Custom fixtures for authentication
const test = baseTest.extend({
    authCredentials: async ({}, use) => {
        const credentials = {
            username: "{auth_username}",
            password: "{auth_password}"
        };
        await use(credentials);
    }
});

export { test, expect };