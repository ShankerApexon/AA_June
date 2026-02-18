import { test, expect, Page } from '@playwright/test';

/* ======================
   Common Test Data
====================== */
const BASE_URL = 'https://your-app-url.com';

const users = {
  validUser: {
    email: 'user@test.com',
    password: 'Password@123',
  },
  invalidUser: {
    email: 'user@test.com',
    password: 'WrongPass',
  },
  unregisteredUser: {
    email: 'nouser@test.com',
    password: 'Password@123',
  },
  admin: {
    email: 'admin@test.com',
    password: 'Admin@123',
  },
};

/* ======================
   Helper Functions
====================== */
async function login(page: Page, email: string, password: string) {
  await page.goto(`${BASE_URL}/login`);
  await page.fill('#email', email);
  await page.fill('#password', password);
  await page.click('#loginBtn');
}

async function adminLogin(page: Page) {
  await login(page, users.admin.email, users.admin.password);
}

/* ======================
   US-1: Login Authentication
====================== */
test.describe('US-1 Login Authentication', () => {

  test('TC-1.1 Successful Login', async ({ page }) => {
    await login(page, users.validUser.email, users.validUser.password);
    await expect(page).toHaveURL(/dashboard/);
  });

  test('TC-1.2 Login with Invalid Password', async ({ page }) => {
    await login(page, users.invalidUser.email, users.invalidUser.password);
    await expect(page.locator('.error-message')).toBeVisible();
  });

  test('TC-1.3 Login with Unregistered Email', async ({ page }) => {
    await login(page, users.unregisteredUser.email, users.unregisteredUser.password);
    await expect(page.locator('.error-message')).toBeVisible();
  });

  test('TC-1.4 Empty Fields Validation', async ({ page }) => {
    await page.goto(`${BASE_URL}/login`);
    await page.click('#loginBtn');
    await expect(page.locator('.validation-error')).toHaveCount(2);
  });

  test('TC-1.5 Session Timeout', async ({ page }) => {
    await login(page, users.validUser.email, users.validUser.password);

    // Simulate session expiry (example)
    await page.waitForTimeout(300000); // 5 minutes
    await page.reload();

    await expect(page).toHaveURL(/login/);
  });

});

/* ======================
   US-2: Password Reset via OTP
====================== */
test.describe('US-2 Password Reset via Email OTP', () => {

  test('TC-2.1 Successful Password Reset', async ({ page }) => {
    await page.goto(`${BASE_URL}/login`);
    await page.click('#forgotPassword');
    await page.fill('#email', users.validUser.email);
    await page.click('#sendOtp');

    await page.fill('#otp', '123456'); // mock OTP
    await page.fill('#newPassword', 'NewPass@123');
    await page.fill('#confirmPassword', 'NewPass@123');
    await page.click('#resetPassword');

    await expect(page.locator('.success-message')).toBeVisible();
  });

  test('TC-2.2 Invalid OTP Entry', async ({ page }) => {
    await page.goto(`${BASE_URL}/forgot-password`);
    await page.fill('#email', users.validUser.email);
    await page.click('#sendOtp');

    await page.fill('#otp', '000000');
    await page.click('#verifyOtp');

    await expect(page.locator('.error-message')).toBeVisible();
  });

  test('TC-2.3 Expired OTP', async ({ page }) => {
    await page.goto(`${BASE_URL}/forgot-password`);
    await page.fill('#email', users.validUser.email);
    await page.click('#sendOtp');

    await page.waitForTimeout(180000); // OTP expiry
    await page.fill('#otp', '123456');
    await page.click('#verifyOtp');

    await expect(page.locator('.otp-expired')).toBeVisible();
  });

  test('TC-2.4 Password Mismatch', async ({ page }) => {
    await page.goto(`${BASE_URL}/forgot-password`);
    await page.fill('#email', users.validUser.email);
    await page.click('#sendOtp');

    await page.fill('#otp', '123456');
    await page.fill('#newPassword', 'NewPass@123');
    await page.fill('#confirmPassword', 'WrongPass@123');
    await page.click('#resetPassword');

    await expect(page.locator('.password-mismatch')).toBeVisible();
  });

  test('TC-2.5 Unregistered Email', async ({ page }) => {
    await page.goto(`${BASE_URL}/forgot-password`);
    await page.fill('#email', users.unregisteredUser.email);
    await page.click('#sendOtp');

    await expect(page.locator('.error-message')).toBeVisible();
  });

});

/* ======================
   US-3: Product Search & Filters
====================== */
test.describe('US-3 Product Search with Filters', () => {

  test('TC-3.1 Search by Keyword', async ({ page }) => {
    await page.goto(`${BASE_URL}/products`);
    await page.fill('#search', 'Laptop');
    await page.click('#searchBtn');

    await expect(page.locator('.product-card')).toHaveCountGreaterThan(0);
  });

  test('TC-3.2 Filter by Price Range', async ({ page }) => {
    await page.goto(`${BASE_URL}/products`);
    await page.fill('#minPrice', '500');
    await page.fill('#maxPrice', '1000');
    await page.click('#applyFilters');

    await expect(page.locator('.product-card')).toHaveCountGreaterThan(0);
  });

  test('TC-3.3 Filter by Category', async ({ page }) => {
    await page.goto(`${BASE_URL}/products`);
    await page.selectOption('#category', 'electronics');
    await page.click('#applyFilters');

    await expect(page.locator('.product-card')).toHaveCountGreaterThan(0);
  });

  test('TC-3.4 Filter by Rating', async ({ page }) => {
    await page.goto(`${BASE_URL}/products`);
    await page.selectOption('#rating', '4');
    await page.click('#applyFilters');

    await expect(page.locator('.product-card')).toHaveCountGreaterThan(0);
  });

  test('TC-3.5 No Results Found', async ({ page }) => {
    await page.goto(`${BASE_URL}/products`);
    await page.fill('#search', 'xyzinvalid');
    await page.click('#searchBtn');

    await expect(page.locator('.no-results')).toBeVisible();
  });

});

/* ======================
   US-4: Order Tracking
====================== */
test.describe('US-4 Order Tracking', () => {

  test.beforeEach(async ({ page }) => {
    await login(page, users.validUser.email, users.validUser.password);
  });

  test('TC-4.1 View Order Status', async ({ page }) => {
    await page.goto(`${BASE_URL}/my-orders`);
    await page.click('.order-item:first-child');

    await expect(page.locator('.order-status')).toBeVisible();
  });

  test('TC-4.2 Order Status Update', async ({ page }) => {
    await page.goto(`${BASE_URL}/my-orders`);
    await page.reload();

    await expect(page.locator('.order-status')).toBeVisible();
  });

  test('TC-4.3 View Expected Delivery Date', async ({ page }) => {
    await page.goto(`${BASE_URL}/my-orders`);
    await page.click('.order-item:first-child');

    await expect(page.locator('.delivery-date')).toBeVisible();
  });

  test('TC-4.4 Open Carrier Tracking Link', async ({ page }) => {
    await page.goto(`${BASE_URL}/my-orders`);
    await page.click('.track-shipment');

    await expect(page).toHaveURL(/tracking/);
  });

  test('TC-4.5 No Orders Found', async ({ page }) => {
    await page.goto(`${BASE_URL}/my-orders`);
    await expect(page.locator('.no-orders')).toBeVisible();
  });

});

/* ======================
   US-5: Admin – User Management
====================== */
test.describe('US-5 Admin User Management', () => {

  test.beforeEach(async ({ page }) => {
    await adminLogin(page);
  });

  test('TC-5.1 View User List', async ({ page }) => {
    await page.goto(`${BASE_URL}/admin/users`);
    await expect(page.locator('.user-row')).toHaveCountGreaterThan(0);
  });

  test('TC-5.2 Deactivate User Account', async ({ page }) => {
    await page.goto(`${BASE_URL}/admin/users`);
    await page.click('.deactivate-btn:first-child');
    await page.click('#confirm');

    await expect(page.locator('.status-inactive')).toBeVisible();
  });

  test('TC-5.3 Reactivate User Account', async ({ page }) => {
    await page.goto(`${BASE_URL}/admin/users`);
    await page.click('.reactivate-btn:first-child');
    await page.click('#confirm');

    await expect(page.locator('.status-active')).toBeVisible();
  });

  test('TC-5.4 Reset User Password', async ({ page }) => {
    await page.goto(`${BASE_URL}/admin/users`);
    await page.click('.reset-password-btn:first-child');
    await page.click('#confirm');

    await expect(page.locator('.success-message')).toBeVisible();
  });

  test('TC-5.5 Audit Log Entry', async ({ page }) => {
    await page.goto(`${BASE_URL}/admin/audit-logs`);
    await page.reload();

    await expect(page.locator('.audit-log-row')).toHaveCountGreaterThan(0);
  });

});
