
    import { defineConfig, devices } from '@playwright/test';

    export default defineConfig({
    testDir: './tests',
    timeout: 60000,
    expect: { timeout: 10000 },
    fullyParallel: true,
    reporter: [
            ['html', { open: 'never' }]
        ],
    use: {
        baseURL: 'https://www.geeksforgeeks.org/',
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
    