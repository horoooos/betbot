export function cycleHealth(data, now = Date.now()) {
  const updated = Date.parse(data?.updated_at);
  if (!Number.isFinite(updated) || updated > now + 300000) return {state: 'unknown', label: '● нет данных', updated: null};
  if (now - updated > 20 * 60000) return {state: 'stale', label: '● нет обновлений', updated};
  if (data.phase === 'failed' || (data.phase !== 'running' && data.exit_code !== 0)) return {state: 'failed', label: '● ошибка цикла', updated};
  if (!['running', 'completed'].includes(data.phase)) return {state: 'unknown', label: '● нет данных', updated};
  return {state: 'ok', label: '● работает', updated};
}
