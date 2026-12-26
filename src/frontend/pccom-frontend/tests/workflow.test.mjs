import test from 'node:test'
import assert from 'node:assert/strict'
import {
  contentActions, normalizeContent, buildPlaylists, contentToForm, formToCreateBody,
  formToPatch, phaseOf, workflowStage, validMediaUrl,
} from '../src/ledContent.ts'
import {
  emptyEmergencyForm, formToBody, normalizeEmergencyList, remainingFrom,
  validateEmergencyForm, broadcastLatency,
} from '../src/emergencyModel.ts'
import { normalizeAlerts, countActiveByFault } from '../src/alertModel.ts'
import { normalizeStatus } from '../src/status.ts'

const actor = (role, id = 'user') => ({roles: [role], user_id: id})
const content = (status, extra = {}) => normalizeContent({
  contentId: 'c', status, authorId: 'author', title: 'Thử nghiệm',
  targetIds: ['led1'], mediaType: 'image/png', mediaUri: 'https://example.org/a.png',
  startAt: '2026-12-02T05:15:29Z', endAt: '2027-01-01T12:35:12Z', timeZone: 'Asia/Ho_Chi_Minh',
  pendingApprovalId: status === 'review' ? 'ap' : null, ...extra,
})
const can = (status, role, action, id) => contentActions(content(status), actor(role, id))[action].allowed

test('Draft can be submitted by author or administrator only', () => {
  assert.ok(can('draft','CONTENT_AUTHOR','submit','author'))
  assert.ok(can('draft','ADMIN','submit'))
  assert.ok(!can('draft','CONTENT_AUTHOR','submit'))
  assert.ok(!can('draft','OPERATOR','validate'))
  assert.ok(!can('review','CONTENT_AUTHOR','submit','author'))
  assert.equal(workflowStage(content('draft', {validationStatus:'passed'})), 1)
})
test('Independent review is mandatory, including for admin', () => {
  assert.ok(can('review','CONTENT_APPROVER','approve'))
  assert.ok(!can('review','ADMIN','approve','author'))
  assert.ok(!can('review','CONTENT_APPROVER','approve','author'))
  assert.ok(!contentActions(content('review',{pendingApprovalId:null}),actor('ADMIN')).approve.allowed)
  assert.ok(!can('approved','ADMIN','approve'))
  assert.ok(!can('review','CONTENT_PUBLISHER','publish'))
})
test('Schedule, publish and revoke respect the Backend roles', () => {
  for (const role of ['ADMIN','OPERATOR','CONTENT_PUBLISHER']) assert.ok(can('approved',role,'publish'))
  for (const state of ['approved','scheduled','active']) {
    for (const role of ['ADMIN','OPERATOR','CONTENT_PUBLISHER','CONTENT_APPROVER']) assert.ok(can(state,role,'revoke'))
    assert.ok(!can(state,'AUDITOR','revoke'))
  }
  assert.ok(!can('revoked','ADMIN','revoke'))
  assert.equal(phaseOf(content('scheduled')), 'scheduled')
  assert.equal(workflowStage(content('review')), 2)
  assert.equal(workflowStage(content('active')), 5)
})
test('Playlist groups, order, timestamps and explicit rights removal', () => {
  const original = content('draft', { contentRightsReference: 'rights' })
  const form = contentToForm(original,'UTC')
  assert.deepEqual(formToPatch(original,form), {})
  form.contentRightsReference = ''
  assert.deepEqual(formToPatch(original,form),{contentRightsReference:null})
  form.playlistItems.unshift({...form.playlistItems[0], title:'First', mediaUri:'https://example.org/b.png'})
  const body = formToCreateBody(form)
  assert.deepEqual(body.playlistItems.map(i=>i.orderIndex), [0,1])
  assert.equal(body.mediaUri, body.playlistItems[0].mediaUri)
  assert.equal(buildPlaylists([original,content('expired')], [{assetId:'led1'}],false)[0].entries.length,1)
  assert.equal(validMediaUrl('javascript:noop'),false)
})
test('Three live states and legacy fault are distinct from unknown', () => {
  assert.deepEqual(['online','DEGRADED','offline','fault',null].map(normalizeStatus),
    ['online','degraded','offline','degraded','unknown'])
})
test('F01–F04 counts and HIGH severity survive normalization', () => {
  const alerts = normalizeAlerts({items:['F01','F02','F03','F04'].map(fault_code=>({fault_code, severity:'HIGH'}))})
  assert.equal(alerts[0].severity,'high')
  assert.deepEqual(countActiveByFault(alerts),{F01:1,F02:1,F03:1,F04:1})
})
const form = {
  ...emptyEmergencyForm(), title:'Diễn tập', message:'Thông báo', approvalAuthority:'QA',
  emergencyReason:'Kiểm thử', targetIds:['screen'], confirmed:true, mfaCode:'001 234',
}
test('Emergency requires explicit consent, targets and a valid second factor', () => {
  for (const patch of [{confirmed:false},{mfaCode:'12345'},{title:' '},{targetIds:[]},{method:'dual'}]) {
    const invalid = {...form,...patch}
    assert.ok(Object.keys(validateEmergencyForm(invalid)).length)
    assert.throws(()=>formToBody(invalid))
  }
})
test('Emergency payload includes exactly one method and the correct confirmation field', () => {
  const one = formToBody({...form, secondaryPassword:'discard'})
  assert.equal(one.mfaCode,'001234')
  assert.ok(one.confirmOverride)
  assert.equal(one.severity,'CRITICAL')
  assert.equal(one.authorityName,'QA')
  assert.ok(!('secondaryPassword' in one))
  const two = formToBody({...form,method:'dual',secondaryUsername:'reviewer',secondaryPassword:'test'})
  assert.equal(two.secondaryUsername,'reviewer')
  assert.ok(!('mfaCode' in two))
})
test('Broadcast ID, target state, countdown and data quality follow server values', () => {
  const [e] = normalizeEmergencyList({items:[{broadcastId:'b', status:'active', remainingTtlSeconds:9, ttlSeconds:900,
    severity:'WARNING', activatedAt:'2026-12-01T08:00:00Z', targets:[{assetId:'x',state:'queued'}]}]})
  assert.equal(e.emergencyId,'b')
  assert.equal(e.targets[0].targetId,'x')
  assert.equal(e.targets[0].status,'queued')
  assert.equal(e.severityLevel,'warning')
  assert.equal(remainingFrom(e,1000,3000).seconds,7)
  assert.equal(remainingFrom(e,1000,90000).seconds,0)
  assert.equal(broadcastLatency(e),null)
  assert.throws(()=>normalizeEmergencyList({items:[{}]}))
})
