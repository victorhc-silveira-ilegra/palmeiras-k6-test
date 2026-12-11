export default {
  testRunner: 'vitest',
  vitest: { configFile: 'vitest.config.ts' },
  ignorePatterns: ['.venv', '.env', 'coverage', 'dist', 'reports'],
  mutate: ['src/domain/policies/ResponseSafetyPolicy.ts'],
  coverageAnalysis: 'perTest',
  concurrency: 2,
  thresholds: { high: 95, low: 85, break: 80 },
  reporters: ['clear-text', 'json'],
  jsonReporter: { fileName: 'coverage/mutation.json' },
};
