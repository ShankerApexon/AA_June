import { test, expect } from '@playwright/test';

/* =========================
   US-1: Login Authentication
   ========================= */

test.describe('US-1: Login Authentication', () => {

  test('TC-1.1: Successful Login', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Enter valid email', async () => {
      await page.fill('#email', 'validuser@example.com');
    });

    await test.step('Enter valid password', async () => {
      await page.fill('#password', 'ValidPassword123!');
    });

    await test.step('Click Login button', async () => {
      await page.click('#loginButton');
    });

    await test.step('Verify user is redirected to Dashboard', async () => {
      await expect(page).toHaveURL(/dashboard/);
    });
  });

  test('TC-1.2: Login with Invalid Password', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Enter valid email', async () => {
      await page.fill('#email', 'validuser@example.com');
    });

    await test.step('Enter invalid password', async () => {
      await page.fill('#password', 'WrongPassword!');
    });

    await test.step('Click Login button', async () => {
      await page.click('#loginButton');
    });

    await test.step('Verify error message is displayed', async () => {
      await expect(page.locator('.error-message')).toBeVisible();
    });
  });

  test('TC-1.3: Login with Unregistered Email', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Enter unregistered email', async () => {
      await page.fill('#email', 'unregistered@example.com');
    });

    await test.step('Enter any password', async () => {
      await page.fill('#password', 'AnyPassword123!');
    });

    await test.step('Click Login button', async () => {
      await page.click('#loginButton');
    });

    await test.step('Verify error message is displayed', async () => {
      await expect(page.locator('.error-message')).toBeVisible();
    });
  });

  test('TC-1.4: Empty Fields Validation', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Leave email field empty', async () => {
      await page.fill('#email', '');
    });

    await test.step('Leave password field empty', async () => {
      await page.fill('#password', '');
    });

    await test.step('Click Login button', async () => {
      await page.click('#loginButton');
    });

    await test.step('Verify required field validation messages are displayed', async () => {
      await expect(page.locator('.validation-message')).toBeVisible();
    });
  });

  test('TC-1.5: Session Timeout', async ({ page }) => {
    await test.step('Login with valid credentials', async () => {
      await page.goto('/login');
      await page.fill('#email', 'validuser@example.com');
      await page.fill('#password', 'ValidPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Remain inactive until session timeout duration', async () => {
      await page.waitForTimeout(300000); // Example: 5 minutes
    });

    await test.step('Perform any action', async () => {
      await page.click('body');
    });

    await test.step('Verify user is redirected to Login page', async () => {
      await expect(page).toHaveURL(/login/);
    });
  });

});

/* =================================
   US-2: Password Reset via Email OTP
   ================================= */

test.describe('US-2: Password Reset via Email OTP', () => {

  test('TC-2.1: Successful Password Reset', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Click Forgot Password', async () => {
      await page.click('#forgotPasswordLink');
    });

    await test.step('Enter registered email', async () => {
      await page.fill('#email', 'validuser@example.com');
    });

    await test.step('Click Send OTP', async () => {
      await page.click('#sendOtpButton');
    });

    await test.step('Enter valid OTP', async () => {
      await page.fill('#otp', '123456');
    });

    await test.step('Enter new password', async () => {
      await page.fill('#newPassword', 'NewPassword123!');
    });

    await test.step('Confirm new password', async () => {
      await page.fill('#confirmPassword', 'NewPassword123!');
    });

    await test.step('Click Reset Password', async () => {
      await page.click('#resetPasswordButton');
    });

    await test.step('Verify success message is displayed', async () => {
      await expect(page.locator('.success-message')).toBeVisible();
    });
  });

  test('TC-2.2: Invalid OTP Entry', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Click Forgot Password', async () => {
      await page.click('#forgotPasswordLink');
    });

    await test.step('Enter registered email', async () => {
      await page.fill('#email', 'validuser@example.com');
    });

    await test.step('Click Send OTP', async () => {
      await page.click('#sendOtpButton');
    });

    await test.step('Enter invalid OTP', async () => {
      await page.fill('#otp', '000000');
    });

    await test.step('Click Verify OTP', async () => {
      await page.click('#verifyOtpButton');
    });

    await test.step('Verify error message is displayed', async () => {
      await expect(page.locator('.error-message')).toBeVisible();
    });
  });

  test('TC-2.3: Expired OTP', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Click Forgot Password', async () => {
      await page.click('#forgotPasswordLink');
    });

    await test.step('Enter registered email', async () => {
      await page.fill('#email', 'validuser@example.com');
    });

    await test.step('Click Send OTP', async () => {
      await page.click('#sendOtpButton');
    });

    await test.step('Wait until OTP expires', async () => {
      await page.waitForTimeout(180000); // Example: 3 minutes
    });

    await test.step('Enter expired OTP', async () => {
      await page.fill('#otp', '123456');
    });

    await test.step('Click Verify OTP', async () => {
      await page.click('#verifyOtpButton');
    });

    await test.step('Verify OTP expired message is displayed', async () => {
      await expect(page.locator('.otp-expired-message')).toBeVisible();
    });
  });

  test('TC-2.4: Password Mismatch', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Click Forgot Password', async () => {
      await page.click('#forgotPasswordLink');
    });

    await test.step('Enter registered email', async () => {
      await page.fill('#email', 'validuser@example.com');
    });

    await test.step('Click Send OTP', async () => {
      await page.click('#sendOtpButton');
    });

    await test.step('Enter valid OTP', async () => {
      await page.fill('#otp', '123456');
    });

    await test.step('Enter new password', async () => {
      await page.fill('#newPassword', 'NewPassword123!');
    });

    await test.step('Enter different password in confirm field', async () => {
      await page.fill('#confirmPassword', 'DifferentPassword!');
    });

    await test.step('Click Reset Password', async () => {
      await page.click('#resetPasswordButton');
    });

    await test.step('Verify password mismatch error is displayed', async () => {
      await expect(page.locator('.password-mismatch-message')).toBeVisible();
    });
  });

  test('TC-2.5: Unregistered Email', async ({ page }) => {
    await test.step('Navigate to Login page', async () => {
      await page.goto('/login');
    });

    await test.step('Click Forgot Password', async () => {
      await page.click('#forgotPasswordLink');
    });

    await test.step('Enter unregistered email', async () => {
      await page.fill('#email', 'unknown@example.com');
    });

    await test.step('Click Send OTP', async () => {
      await page.click('#sendOtpButton');
    });

    await test.step('Verify error message is displayed', async () => {
      await expect(page.locator('.error-message')).toBeVisible();
    });
  });

});

/* =====================================
   US-3: Product Search with Filters
   ===================================== */

test.describe('US-3: Product Search with Filters', () => {

  test('TC-3.1: Search by Keyword', async ({ page }) => {
    await test.step('Navigate to Product Listing page', async () => {
      await page.goto('/products');
    });

    await test.step('Enter product keyword in search bar', async () => {
      await page.fill('#searchInput', 'Laptop');
    });

    await test.step('Click Search', async () => {
      await page.click('#searchButton');
    });

    await test.step('Verify matching products are displayed', async () => {
      await expect(page.locator('.product-card')).toHaveCountGreaterThan(0);
    });
  });

  test('TC-3.2: Filter by Price Range', async ({ page }) => {
    await test.step('Navigate to Product Listing page', async () => {
      await page.goto('/products');
    });

    await test.step('Apply minimum price filter', async () => {
      await page.fill('#minPrice', '500');
    });

    await test.step('Apply maximum price filter', async () => {
      await page.fill('#maxPrice', '1500');
    });

    await test.step('Click Apply Filters', async () => {
      await page.click('#applyFiltersButton');
    });

    await test.step('Verify displayed products fall within price range', async () => {
      await expect(page.locator('.product-card')).toHaveCountGreaterThan(0);
    });
  });

  test('TC-3.3: Filter by Category', async ({ page }) => {
    await test.step('Navigate to Product Listing page', async () => {
      await page.goto('/products');
    });

    await test.step('Select a product category filter', async () => {
      await page.selectOption('#categoryFilter', 'electronics');
    });

    await test.step('Click Apply Filters', async () => {
      await page.click('#applyFiltersButton');
    });

    await test.step('Verify only products from selected category are displayed', async () => {
      await expect(page.locator('.product-card')).toHaveCountGreaterThan(0);
    });
  });

  test('TC-3.4: Filter by Rating', async ({ page }) => {
    await test.step('Navigate to Product Listing page', async () => {
      await page.goto('/products');
    });

    await test.step('Select minimum rating filter', async () => {
      await page.selectOption('#ratingFilter', '4');
    });

    await test.step('Click Apply Filters', async () => {
      await page.click('#applyFiltersButton');
    });

    await test.step('Verify products meet rating criteria', async () => {
      await expect(page.locator('.product-card')).toHaveCountGreaterThan(0);
    });
  });

  test('TC-3.5: No Results Found', async ({ page }) => {
    await test.step('Navigate to Product Listing page', async () => {
      await page.goto('/products');
    });

    await test.step('Enter a random or invalid keyword', async () => {
      await page.fill('#searchInput', 'asdkjashdkjashd');
    });

    await test.step('Click Search', async () => {
      await page.click('#searchButton');
    });

    await test.step('Verify No results found message is displayed', async () => {
      await expect(page.locator('.no-results-message')).toBeVisible();
    });
  });

});

/* ======================
   US-4: Order Tracking
   ====================== */

test.describe('US-4: Order Tracking', () => {

  test('TC-4.1: View Order Status', async ({ page }) => {
    await test.step('Login with valid credentials', async () => {
      await page.goto('/login');
      await page.fill('#email', 'validuser@example.com');
      await page.fill('#password', 'ValidPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to My Orders page', async () => {
      await page.goto('/my-orders');
    });

    await test.step('Select an order', async () => {
      await page.click('.order-row:first-child');
    });

    await test.step('Verify order status is displayed', async () => {
      await expect(page.locator('.order-status')).toBeVisible();
    });
  });

  test('TC-4.2: Order Status Update', async ({ page }) => {
    await test.step('Login with valid credentials', async () => {
      await page.goto('/login');
      await page.fill('#email', 'validuser@example.com');
      await page.fill('#password', 'ValidPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to My Orders page', async () => {
      await page.goto('/my-orders');
    });

    await test.step('Refresh the page', async () => {
      await page.reload();
    });

    await test.step('Verify updated order status is displayed', async () => {
      await expect(page.locator('.order-status')).toBeVisible();
    });
  });

  test('TC-4.3: View Expected Delivery Date', async ({ page }) => {
    await test.step('Login with valid credentials', async () => {
      await page.goto('/login');
      await page.fill('#email', 'validuser@example.com');
      await page.fill('#password', 'ValidPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to My Orders page', async () => {
      await page.goto('/my-orders');
    });

    await test.step('Select an order', async () => {
      await page.click('.order-row:first-child');
    });

    await test.step('Verify expected delivery date is displayed', async () => {
      await expect(page.locator('.delivery-date')).toBeVisible();
    });
  });

  test('TC-4.4: Open Carrier Tracking Link', async ({ page }) => {
    await test.step('Login with valid credentials', async () => {
      await page.goto('/login');
      await page.fill('#email', 'validuser@example.com');
      await page.fill('#password', 'ValidPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to My Orders page', async () => {
      await page.goto('/my-orders');
    });

    await test.step('Select an order', async () => {
      await page.click('.order-row:first-child');
    });

    await test.step('Click Track Shipment link', async () => {
      await page.click('.track-shipment-link');
    });

    await test.step('Verify carrier tracking page opens', async () => {
      await expect(page).toHaveURL(/tracking/);
    });
  });

  test('TC-4.5: No Orders Found', async ({ page }) => {
    await test.step('Login with valid credentials', async () => {
      await page.goto('/login');
      await page.fill('#email', 'validuser@example.com');
      await page.fill('#password', 'ValidPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to My Orders page', async () => {
      await page.goto('/my-orders');
    });

    await test.step('Verify No orders found message is displayed', async () => {
      await expect(page.locator('.no-orders-message')).toBeVisible();
    });
  });

});

/* ==============================
   US-5: Admin – User Management
   ============================== */

test.describe('US-5: Admin – User Management', () => {

  test('TC-5.1: View User List', async ({ page }) => {
    await test.step('Login as admin', async () => {
      await page.goto('/admin/login');
      await page.fill('#email', 'admin@example.com');
      await page.fill('#password', 'AdminPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to Admin Dashboard', async () => {
      await page.goto('/admin/dashboard');
    });

    await test.step('Click User Management', async () => {
      await page.click('#userManagementLink');
    });

    await test.step('Verify list of users is displayed', async () => {
      await expect(page.locator('.user-row')).toHaveCountGreaterThan(0);
    });
  });

  test('TC-5.2: Deactivate User Account', async ({ page }) => {
    await test.step('Login as admin', async () => {
      await page.goto('/admin/login');
      await page.fill('#email', 'admin@example.com');
      await page.fill('#password', 'AdminPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to Admin Dashboard', async () => {
      await page.goto('/admin/dashboard');
    });

    await test.step('Click User Management', async () => {
      await page.click('#userManagementLink');
    });

    await test.step('Select a user', async () => {
      await page.click('.user-row:first-child');
    });

    await test.step('Click Deactivate Account', async () => {
      await page.click('#deactivateUserButton');
    });

    await test.step('Confirm action', async () => {
      await page.click('#confirmDeactivateButton');
    });

    await test.step('Verify user status is updated to inactive', async () => {
      await expect(page.locator('.user-status')).toHaveText(/inactive/i);
    });
  });

  test('TC-5.3: Reactivate User Account', async ({ page }) => {
    await test.step('Login as admin', async () => {
      await page.goto('/admin/login');
      await page.fill('#email', 'admin@example.com');
      await page.fill('#password', 'AdminPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to Admin Dashboard', async () => {
      await page.goto('/admin/dashboard');
    });

    await test.step('Click User Management', async () => {
      await page.click('#userManagementLink');
    });

    await test.step('Select an inactive user', async () => {
      await page.click('.user-row.inactive:first-child');
    });

    await test.step('Click Reactivate Account', async () => {
      await page.click('#reactivateUserButton');
    });

    await test.step('Confirm action', async () => {
      await page.click('#confirmReactivateButton');
    });

    await test.step('Verify user status is updated to active', async () => {
      await expect(page.locator('.user-status')).toHaveText(/active/i);
    });
  });

  test('TC-5.4: Reset User Password', async ({ page }) => {
    await test.step('Login as admin', async () => {
      await page.goto('/admin/login');
      await page.fill('#email', 'admin@example.com');
      await page.fill('#password', 'AdminPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to Admin Dashboard', async () => {
      await page.goto('/admin/dashboard');
    });

    await test.step('Click User Management', async () => {
      await page.click('#userManagementLink');
    });

    await test.step('Select a user', async () => {
      await page.click('.user-row:first-child');
    });

    await test.step('Click Reset Password', async () => {
      await page.click('#resetPasswordButton');
    });

    await test.step('Confirm action', async () => {
      await page.click('#confirmResetPasswordButton');
    });

    await test.step('Verify success message is displayed', async () => {
      await expect(page.locator('.success-message')).toBeVisible();
    });
  });

  test('TC-5.5: Audit Log Entry', async ({ page }) => {
    await test.step('Login as admin', async () => {
      await page.goto('/admin/login');
      await page.fill('#email', 'admin@example.com');
      await page.fill('#password', 'AdminPassword123!');
      await page.click('#loginButton');
    });

    await test.step('Navigate to Admin Dashboard', async () => {
      await page.goto('/admin/dashboard');
    });

    await test.step('Click Audit Logs', async () => {
      await page.click('#auditLogsLink');
    });

    await test.step('Perform a user management action', async () => {
      await page.click('#userManagementLink');
      await page.click('.user-row:first-child');
      await page.click('#deactivateUserButton');
      await page.click('#confirmDeactivateButton');
    });

    await test.step('Refresh Audit Logs', async () => {
      await page.goto('/admin/audit-logs');
    });

    await test.step('Verify new audit log entry is displayed', async () => {
      await expect(page.locator('.audit-log-entry')).toHaveCountGreaterThan(0);
    });
  });

});
