import test from 'node:test'
import assert from 'node:assert/strict'
import { displayState, isDemo, localTime, stepSeconds, timeline } from '../src/observation.ts'
import { remainingFrom, normalizeEmergency } from '../src/emergencyModel.ts'

const now = Date.parse('2026-12-26T00:00:30Z')
const sample = (minutes, kw, kwh) => ({
  bucket: new Date(now - 30000 - minutes * 60000).toISOString(),
  power_kw: kw,
  energy_kwh: kwh,
  power_assets: +(kw != null),
  energy_assets: +(kwh != null),
})

test('Offline with no last receipt is not a confirmed disconnect', () => {
  assert.equal(displayState({ status: 'offline', last_seen: null }), 'never')
  assert.equal(displayState({ status: 'offline', last_seen: sample(1).bucket }), 'offline')
  assert.equal(displayState({ status: 'unknown', last_seen: null }), 'unknown')
  assert.equal(displayState({ status: 'degraded' }), 'degraded')
})
test('An explicit demo flag overrides fixture markers', () => {
  const w5 = { model: 'W5-TEST', location_name: 'DEMO · W5_LED_001' }
  assert.equal(isDemo(w5), true)
  assert.equal(isDemo({ ...w5, is_demo: false }), false)
  assert.equal(isDemo({ location_name: w5.location_name }), false)
  assert.equal(isDemo({ is_demo: true }), true)
})
test('Device receipt labels use Vietnam time and handle malformed timestamps', () => {
  assert.match(localTime(now), /07:00:30/)
  assert.equal(localTime(null), '—')
  assert.equal(localTime('invalid'), '—')
})
test('BETWEEN includes both partial edge buckets and bounds memory to the selected window', () => {
  for (const [hours, count] of [
    [1, 61],
    [6, 73],
    [24, 289],
  ]) {
    const result = timeline([sample(60 * hours, 0, 1), sample(0, 0, 2), sample(999999, 1, 7)], hours, now)
    assert.equal(result.points.length, count)
    assert.equal(result.total, 3)
    assert.equal(result.energyCount, 2)
    assert.equal(
      Date.parse(result.points[1].bucket) - Date.parse(result.points[0].bucket),
      stepSeconds(hours) * 1000,
    )
  }
})
test('Gaps stay null, power and energy are independent, genuine zero counts', () => {
  const result = timeline([sample(1, 0, 0), sample(3, 0.4, null), sample(4, null, 0.125)], 1, now)
  assert.equal(result.powerCount, 2)
  assert.equal(result.energyCount, 2)
  assert.equal(result.total, 0.125)
  assert.equal(result.latest.power_kw, null)
  assert.equal(result.points.at(-3).energy_kwh, null)
  assert.equal(result.points.at(-2).energy_kwh, 0)
  assert.equal(timeline([sample(0, 0, 0)], 1, now).total, 0)
})
test('Empty or power-only responses cannot produce zero kWh', () => {
  assert.equal(timeline([], 1, now).total, null)
  assert.equal(timeline([sample(0, null, null)], 1, now).hasData, false)
  assert.equal(timeline([sample(0, 0.8, null)], 6, now).total, null)
})
test('Emergency time uses the server offset even with a wrong client clock', () => {
  const item = normalizeEmergency({
    broadcastId: 'b',
    status: 'active',
    serverTime: sample(1).bucket,
    expiresAt: sample(0).bucket,
  })
  assert.deepEqual(remainingFrom(item, 500, 5500), { seconds: 55, source: 'server-clock' })
  assert.equal(remainingFrom(item, 500, 65000).seconds, 0)
})
