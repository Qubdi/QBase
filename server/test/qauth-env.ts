/** The settings QAuth needs (all required), for the tests that build a config without the harness. */
export const QAUTH_ENV = {
    QAUTH_URL: 'https://qauth.example.com',
    QAUTH_CLIENT_ID: 'c_qbase_test',
    SECRETS_KEY: 'k'.repeat(32),
};
