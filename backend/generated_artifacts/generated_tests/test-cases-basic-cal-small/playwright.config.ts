
    import { defineConfig, devices } from '@playwright/test';

    export default defineConfig({
    testDir: './tests',
    timeout: 60000,
    expect: { timeout: 10000 },
    fullyParallel: true,
    reporter: 'html',
    use: {
        baseURL: 'https://testsheepnz.github.io/BasicCalculator.html',
        trace: 'on-first-retry',
        screenshot: 'on',
        video: 'retain-on-failure',
    },
    projects: [
        {
        name: 'chromium',
        use: { ...devices['Desktop Chrome'] },
        },
    ],
    });
    