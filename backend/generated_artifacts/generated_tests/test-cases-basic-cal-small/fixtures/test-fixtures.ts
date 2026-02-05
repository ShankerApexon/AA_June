import { test as baseTest, expect } from '@playwright/test';

// Extend base test if custom fixtures are needed
const test = baseTest;

export { test, expect };