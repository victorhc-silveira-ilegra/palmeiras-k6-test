export default {
  testRunner: 'vitest',
  vitest: { configFile: 'vitest.config.ts' },
  ignorePatterns: ['.venv', '.env', 'coverage', 'dist', 'reports'],
  mutate: ['src/domain/policies/ResponseSafetyPolicy.ts'],
  coverageAnalysis: 'perTest',
  concurrency: 2,
  thresholds: { high: 100, low: 100, break: 100 },
  reporters: ['clear-text', 'json'],
  jsonReporter: { fileName: 'coverage/mutation.json' },
};
