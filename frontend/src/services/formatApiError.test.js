import { formatApiError } from './formatApiError';
import { PROVIDER_MODELS } from '../modules/studio/constants';

test('retired models cannot be selected', () => {
  const models = Object.values(PROVIDER_MODELS).flat();
  expect(models).not.toContain('gpt-5-mini');
  expect(models).not.toContain('gemini-2.5-flash');
  expect(new Set(models).size).toBe(models.length);
});

test('provider errors and proxy outages have distinct messages', () => {
  const format = detail => formatApiError({ response: { status: 502, data: { detail } } });
  expect(format('model_not_found')).toMatch(/choose another model/i);
  expect(format('Bad gateway')).toMatch(/temporarily unavailable/i);
});
