'use strict';
// Agent202 WEKAN-C1 verify, adapted from upstream node suites
// tests/restCustomFieldUpdate.test.cjs / restCustomFieldDelete.test.cjs /
// customFieldGlobalBleed.test.cjs (wekan@8e2364a): execute the REGISTERED
// REST handlers from server/models/customFields.js via vm, with stubs whose
// semantics mirror the real single-board checks:
//   Authentication.checkBoardWriteAccess(user,boardId) throws unless user has
//   write on THAT board only (server/authentication.js:86ff, handler passes
//   only paramBoardId). Mongo selector {_id, boardIds:{$in:[paramBoardId]}}
//   matches a shared doc with boardIds=[A,B] via A. The real
//   CustomFields.before.remove hook (lines 91-102) is also captured and
//   executed by the removeAsync stub, as Meteor collection hooks would.
// Boundary: handler/hook-level execution under upstream node harness
// (package.json test:unit:node -> tests/run-node-suites.cjs); NOT a full
// Meteor+Mongo server run. Boards: attacker write-member of A only.

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', 'server/models/customFields.js'), 'utf8');
const plain = v => JSON.parse(JSON.stringify(v));

let document = { _id: 'F', boardIds: ['A', 'B'], name: 'Original', type: 'text', settings: {} };
const cards = [
  { _id: 'cardA', boardId: 'A', customFields: [{ _id: 'F', value: 'a-val' }] },
  { _id: 'cardB', boardId: 'B', customFields: [{ _id: 'F', value: 'b-secret' }] },
];
const writeBoards = { attacker: ['A'], ownerB: ['B'], outsider: [] };
const readBoards = { attacker: ['A'], ownerB: ['B'], outsider: [] };
let beforeRemove = null;
const handlers = {};

function matches(selector) {
  if (!document || selector._id !== document._id) return false;
  const ids = selector.boardIds && selector.boardIds.$in ? selector.boardIds.$in : [];
  return ids.some(id => document.boardIds.includes(id));
}

const context = {
  WebApp: {
    handlers: Object.fromEntries(['get', 'post', 'put', 'delete'].map(verb => [verb, (url, fn) => { handlers[`${verb} ${url}`] = fn; }])),
  },
  Authentication: {
    async checkBoardAccess(userId, boardId) {
      if (!(readBoards[userId] || []).includes(boardId)) throw new Error('Forbidden');
    },
    async checkBoardWriteAccess(userId, boardId) {
      if (!(writeBoards[userId] || []).includes(boardId)) throw new Error('Forbidden');
    },
  },
  ReactiveCache: {
    async getCustomField(selector) { return matches(selector) ? document : undefined; },
    async getCustomFields(selector) { return document && selector.boardIds.$in.some(id => document.boardIds.includes(id)) ? [document] : []; },
    async getBoard(id) { return { _id: id }; },
  },
  CustomFields: {
    before: { remove(fn) { beforeRemove = fn; } },
    direct: {
      async updateAsync(selector, modifier) {
        if (!matches(selector)) return 0;
        if (modifier.$set) Object.assign(document, plain(modifier.$set));
        return 1;
      },
    },
    async removeAsync(selector) {
      if (!matches(selector)) return 0;
      const doc = document;
      // Meteor would run the captured before.remove hook on collection remove.
      await beforeRemove('attacker', doc);
      document = null;
      return 1;
    },
  },
  customFieldDeletion: async () => {},
  Activities: { async removeAsync() { return 1; }, async insertAsync() { return 1; } },
  Cards: {
    async updateAsync(selector, modifier) {
      let n = 0;
      const boardIds = selector.boardId.$in;
      const fid = selector['customFields._id'];
      for (const card of cards) {
        if (boardIds.includes(card.boardId) && card.customFields.some(cf => cf._id === fid)) {
          card.customFields = card.customFields.filter(cf => cf._id !== fid);
          n += 1;
        }
      }
      return n;
    },
  },
  Random: { id: () => 'rand123456' },
  sendJsonResult(res, result) { res.responses.push(plain(result)); },
};

// Real before.remove hook (server/models/customFields.js:91-102), then real
// registered REST handlers (from first WebApp.handlers.get).
vm.runInNewContext(SOURCE.slice(SOURCE.indexOf('CustomFields.before.remove'), SOURCE.indexOf('WebApp.handlers.get(')), context);
vm.runInNewContext(SOURCE.slice(SOURCE.indexOf('WebApp.handlers.get(')), context);

const GET_ONE = 'get /api/boards/:boardId/custom-fields/:customFieldId';
const PUT_ONE = 'put /api/boards/:boardId/custom-fields/:customFieldId';
const DEL_ONE = 'delete /api/boards/:boardId/custom-fields/:customFieldId';
for (const k of [GET_ONE, PUT_ONE, DEL_ONE]) assert.equal(typeof handlers[k], 'function', `handler ${k}`);
assert.equal(typeof beforeRemove, 'function', 'before.remove captured');

async function call(key, userId, boardId, body) {
  const res = { responses: [] };
  await handlers[key]({ userId, params: { boardId, customFieldId: 'F' }, body: body || {} }, res);
  return res.responses[0];
}

(async () => {
  const b = {};

  const before = await call(GET_ONE, 'ownerB', 'B');
  b.b_owner_get_before = before.code === 200 && before.data.name === 'Original';

  let outsiderDenied = false;
  try { await call(PUT_ONE, 'outsider', 'A', { name: 'Nope' }); } catch (e) { outsiderDenied = /Forbidden/.test(e.message); }
  b.control_nonmember_put_denied = outsiderDenied && document.name === 'Original';

  let attackerViaBDenied = false;
  try { await call(PUT_ONE, 'attacker', 'B', { name: 'Nope' }); } catch (e) { attackerViaBDenied = /Forbidden/.test(e.message); }
  b.attacker_put_via_B_denied = attackerViaBDenied && document.name === 'Original';

  const putRes = await call(PUT_ONE, 'attacker', 'A', { name: 'PWNED' });
  b.attacker_put_via_A_succeeded = putRes.code === 200;

  const afterPut = await call(GET_ONE, 'ownerB', 'B');
  b.b_name_after_attacker_put_is_PWNED = afterPut.code === 200 && afterPut.data.name === 'PWNED';
  b.b_name_after_attacker_put = afterPut.data ? afterPut.data.name : null;

  const cardB = cards.find(c => c._id === 'cardB');
  const cardA = cards.find(c => c._id === 'cardA');
  b.b_card_has_F_value_before_delete = cardB.customFields.some(cf => cf._id === 'F');

  const delRes = await call(DEL_ONE, 'attacker', 'A');
  b.attacker_delete_via_A_succeeded = delRes.code === 200;
  b.b_card_F_values_count_after_delete = cardB.customFields.filter(cf => cf._id === 'F').length;
  b.b_card_values_removed = b.b_card_F_values_count_after_delete === 0;
  b.a_card_values_removed_control = cardA.customFields.filter(cf => cf._id === 'F').length === 0;

  const afterDel = await call(GET_ONE, 'ownerB', 'B');
  b.b_field_gone_after_delete = afterDel.code === 404;

  console.log('AGENT202_RESULTS ' + JSON.stringify(b));

  assert.equal(b.b_owner_get_before, true);
  assert.equal(b.control_nonmember_put_denied, true);
  assert.equal(b.attacker_put_via_B_denied, true);
  assert.equal(b.attacker_put_via_A_succeeded, true);
  assert.equal(b.b_name_after_attacker_put_is_PWNED, true, 'shared field rename via A visible on B');
  assert.equal(b.attacker_delete_via_A_succeeded, true);
  assert.equal(b.b_card_values_removed, true, 'B card values pulled by before.remove');
  assert.equal(b.b_field_gone_after_delete, true);
  console.log('AGENT202_CONFIRMED_HANDLER_LEVEL boundary=node-vm-registered-handlers+before.remove(not-full-meteor-mongo)');
})().catch(e => { console.error(e); process.exit(1); });
