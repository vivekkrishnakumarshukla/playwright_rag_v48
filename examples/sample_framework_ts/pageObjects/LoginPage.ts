export const loginPageLocators = {
  usernameInput: { kind: 'placeholder', value: 'Username', fallback: "[data-test='username']" },
  passwordInput: { kind: 'placeholder', value: 'Password', fallback: "[data-test='password']" },
  loginButton: { kind: 'role', role: 'button', name: 'Login', exact: false, fallback: "[data-test='login-button']" },
} as const;
