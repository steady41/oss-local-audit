'use strict';
// Agent202 WEKAN-C2 verify, adapting agent202's proven node harness
// (tests/run-node-suites.cjs -> tests/*.test.cjs, wekan@8e2364a):
// execute the REAL registered Meteor method `searchUsers` and the REAL
// `sanitizeUserForSearch` from server/models/users.js via vm, with stubs
// whose semantics mirror the real server pieces:
//   ReactiveCache.getCurrentUser() -> Meteor.userAsync() (imports/
//     reactiveCache.js server impl) i.e. the invocation user; here a
//     mutable invocationUserId set per .call({userId}) mirrors that.
//   ReactiveCache.getBoard/getUsers/getCurrentSetting -> Users.find /
//     Boards.findOne / Settings.findOne (same file): getUsers implements
//     the exact $or-regex selector + inclusive fields projection + limit
//     the method passes, with Mongo semantics (dotted path into an array
//     matches if any element matches; projection keeps listed leaves).
//   boardMemberRestriction -> REAL code from server/lib/orgTeamRestriction.js
//     (export syntax stripped), fed {} = default settings (org/team
//     restriction OFF, as off-by-default in the claim).
//   escapeForRegex -> escape-string-regexp semantics.
// Role-gate contrast uses the REAL models/lib/invitationBoardPermission.js
// (canInviteToBoard/memberRoleOf), required directly like upstream
// tests/invitationBoardPermission.test.cjs does.
// Boundary: method-level execution under the upstream node harness; NOT a
// full Meteor+Mongo+DDP run, so the DDPRateLimiter rule (20/10s, users.js:94)
// is code-inspected, not exercised. Fixture emails use a .invalid marker
// domain; this suite prints BOOLEANS/COUNTS ONLY, never addresses.
// Fixture: attacker = active READ-ONLY member of board X; victim is an
// instance user NOT on board X whose emails.address contains ZZMARKER205
// (and no other fixture user/username/fullname contains that string).

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const SOURCE = fs.readFileSync(path.join(__dirname, '..', 'server/models/users.js'), 'utf8');
const RESTRICTION_SRC = fs.readFileSync(path.join(__dirname, '..', 'server/lib/orgTeamRestriction.js'), 'utf8');
const INVITE_ROLES_SRC = fs.readFileSync(path.join(__dirname, '..', 'models/inviteToBoardRolesSettings.js'), 'utf8');
const { canInviteToBoard } = require('../models/lib/invitationBoardPermission');
const { memberRoleOf } = require('../models/lib/boardRoleCapabilities');
const plain = v => JSON.parse(JSON.stringify(v));
const MARKER = 'ZZMARKER205';
const VICTIM_EMAIL = `victim-${MARKER.toLowerCase()}@marker205.invalid`;

// ---- fixture -------------------------------------------------------------
function mkUser(id, username, email, extra) {
  const u = Object.assign({
    _id: id, username, isAdmin: false, loginDisabled: false,
    profile: { fullname: username }, emails: [{ address: email, verified: true }],
    orgs: [], teams: [], authenticationMethod: 'password',
  }, extra || {});
  // Mirrors models/users.js sharesRestrictedOrgOrTeamWith for string-id
  // orgs/teams fixtures (only reached if restriction were enabled; it is not).
  u.sharesRestrictedOrgOrTeamWith = (other, { org = false, team = false } = {}) => {
    const inter = (a, b) => (a || []).some(x => (b || []).includes(x));
    return (org && inter(u.orgs, other.orgs)) || (team && inter(u.teams, other.teams));
  };
  return u;
}
const usersById = {
  attacker: mkUser('attacker', 'attacker205', 'attacker@fixture205.invalid'),
  victim: mkUser('victim', 'victim205', VICTIM_EMAIL),
  outsider: mkUser('outsider', 'outsider205', 'outsider@fixture205.invalid'),
  siteadmin: mkUser('siteadmin', 'siteadmin205', 'siteadmin@fixture205.invalid', { isAdmin: true }),
};
const board = {
  _id: 'BOARD_X',
  members: [
    { userId: 'attacker', isActive: true, isReadOnly: true },
    { userId: 'boardadmin205', isActive: true, isAdmin: true },
  ],
};
const boardsById = { BOARD_X: board };
let invocationUserId = null;

// ---- stubs mirroring real semantics --------------------------------------
class MeteorError extends Error {
  constructor(error, reason) { super(reason || error); this.error = error; this.reason = reason; }
}
let capturedMethods = null;
function getPath(obj, p) {
  if (!p.includes('.')) return obj[p];
  const [parent, leaf] = p.split('.');
  const pv = obj[parent];
  if (Array.isArray(pv)) return pv.map(e => e && e[leaf]);
  return pv ? pv[leaf] : undefined;
}
function matchesCond(value, cond) {
  // RegExp created inside the vm realm fails host `instanceof`; tag-check it.
  if (Object.prototype.toString.call(cond) === '[object RegExp]') {
    if (Array.isArray(value)) return value.some(v => matchesCond(v, cond));
    return typeof value === 'string' && cond.test(value);
  }
  return value === cond;
}
function matchSelector(doc, sel) {
  if (sel.$or) return sel.$or.some(clause => Object.entries(clause).every(([k, c]) => matchesCond(getPath(doc, k), c)));
  return Object.entries(sel).every(([k, c]) => matchesCond(getPath(doc, k), c));
}
function project(doc, fields) {
  if (!fields) return plain(doc);
  const out = {};
  if (doc._id !== undefined) out._id = doc._id;
  for (const [p, v] of Object.entries(fields)) {
    if (!v || p === '_id') continue;
    if (!p.includes('.')) { if (doc[p] !== undefined) out[p] = plain(doc[p]); continue; }
    const [parent, leaf] = p.split('.');
    const pv = doc[parent];
    if (Array.isArray(pv)) out[parent] = pv.map(e => { const o = {}; if (e && e[leaf] !== undefined) o[leaf] = e[leaf]; return o; });
    else if (pv && pv[leaf] !== undefined) out[parent] = { [leaf]: pv[leaf] };
  }
  return out;
}
const context = {
  process: { env: {} },
  Meteor: {
    Error: MeteorError,
    methods(obj) { capturedMethods = obj; },
    isServer: true,
  },
  check(value, pattern) {
    if (pattern === String && typeof value !== 'string') throw new Error('Match failed');
    if (pattern === Object && (typeof value !== 'object' || value === null)) throw new Error('Match failed');
  },
  Match: { OneOf: () => Object },
  escapeForRegex: s => String(s).replace(/[.*+?^${}()|[\]\\]/g, '\\$&'),
  ReactiveCache: {
    async getCurrentUser() { return usersById[invocationUserId] || null; },
    async getBoard(id) { return boardsById[id]; },
    async getCurrentSetting() { return {}; },
    async getUser(id) { return usersById[id]; },
    async getUsers(selector, options = {}) {
      let rows = Object.values(usersById).filter(u => matchSelector(u, selector)).map(u => project(u, options.fields));
      if (options.limit) rows = rows.slice(0, options.limit);
      return rows;
    },
  },
};

// ---- execute REAL code slices --------------------------------------------
const sanitizeStart = SOURCE.indexOf('const sanitizeUserForSearch');
const methodsStart = SOURCE.indexOf('Meteor.methods({', sanitizeStart);
assert.ok(sanitizeStart > 0 && methodsStart > sanitizeStart, 'slice anchors');
const sanitizeSlice = SOURCE.slice(sanitizeStart, methodsStart);
const searchStart = SOURCE.indexOf('async searchUsers(query, boardId)', methodsStart);
assert.ok(searchStart > 0, 'searchUsers anchor');
const blockEnd = SOURCE.indexOf('\n});', searchStart);
assert.ok(blockEnd > 0, 'methods block end');
const methodsSlice = SOURCE.slice(methodsStart, blockEnd + 4);
const searchUsersBody = SOURCE.slice(searchStart, blockEnd);
const restrictionSrc = RESTRICTION_SRC
  .replace(/^export function /gm, 'function ')
  .replace(/^export default .*;$/gm, '');
vm.runInNewContext(
  restrictionSrc + '\n' + sanitizeSlice + '\n' + methodsSlice +
  '\n;globalThis.__restriction = boardMemberRestriction;',
  context,
);
assert.equal(typeof capturedMethods.searchUsers, 'function', 'real searchUsers registered');
assert.equal(typeof context.__restriction, 'function', 'real boardMemberRestriction loaded');

async function callAs(userId, query, boardId) {
  invocationUserId = userId;
  return capturedMethods.searchUsers.call({ userId }, query, boardId);
}
const hasVictimEmail = rows => Array.isArray(rows) && rows.some(r =>
  r._id === 'victim' && Array.isArray(r.emails) && r.emails.some(e => e.address === VICTIM_EMAIL));

(async () => {
  const b = {};

  // Role-gate premise, from REAL permission lib + REAL default-roles source.
  const attackerMember = board.members.find(m => m.userId === 'attacker');
  b.attacker_role = memberRoleOf(attackerMember);
  b.readonly_can_invite_default = canInviteToBoard(usersById.attacker, board, ['board-admin', 'normal']);
  b.default_roles_exclude_readonly = !/INVITE_TO_BOARD_ROLES_DEFAULT\s*=\s*\[[^\]]*'read-only'/.test(INVITE_ROLES_SRC);
  b.searchUsers_calls_canInvite = searchUsersBody.includes('canInviteToBoard');
  b.searchUsers_calls_roleMayInvite = searchUsersBody.includes('roleMayInvite');
  b.searchUsers_mentions_allowedRoles = searchUsersBody.includes('allowedRoles');
  b.searchUsers_searches_emails_address = searchUsersBody.includes("'emails.address': searchRegex");
  b.searchUsers_membership_gate = searchUsersBody.includes('memberItem.userId === currentUser._id') && searchUsersBody.includes('member.isActive');
  b.restriction_default_off = JSON.stringify(context.__restriction({})) === JSON.stringify({ org: false, team: false });

  // Attacker shot: read-only board member, victim NOT on board. Single call.
  const atk = await callAs('attacker', MARKER, 'BOARD_X');
  b.attacker_result_count = atk.length;
  b.victim_email_returned_to_readonly = hasVictimEmail(atk);
  b.victim_id_in_results = atk.some(r => r._id === 'victim');
  b.result_has_emails_address_field = atk.some(r => Array.isArray(r.emails) && r.emails.some(e => typeof e.address === 'string'));

  // Control: non-member of any board.
  let nonmemberError = null;
  try { await callAs('outsider', MARKER, 'BOARD_X'); } catch (e) { nonmemberError = e.error || e.message; }
  b.nonmember_denied = nonmemberError === 'not-authorized';
  b.nonmember_error = nonmemberError;

  // Control: global admin (not a board member) — sanity that search works.
  const adm = await callAs('siteadmin', MARKER, 'BOARD_X');
  b.admin_result_count = adm.length;
  b.admin_search_finds_victim = hasVictimEmail(adm);

  // Control: anonymous.
  let anonError = null;
  try { await callAs(null, MARKER, 'BOARD_X'); } catch (e) { anonError = e.error || e.message; }
  b.anon_denied = anonError === 'not-logged-in';

  console.log('AGENT205_RESULTS ' + JSON.stringify(b));

  assert.equal(b.attacker_role, 'read-only');
  assert.equal(b.readonly_can_invite_default, false, 'read-only may not invite under default roles');
  assert.equal(b.default_roles_exclude_readonly, true);
  assert.equal(b.searchUsers_calls_canInvite, false, 'searchUsers never calls canInviteToBoard');
  assert.equal(b.searchUsers_calls_roleMayInvite, false, 'searchUsers never calls roleMayInvite');
  assert.equal(b.searchUsers_searches_emails_address, true);
  assert.equal(b.searchUsers_membership_gate, true);
  assert.equal(b.restriction_default_off, true);
  assert.equal(b.nonmember_denied, true, 'non-member denied');
  assert.equal(b.anon_denied, true, 'anonymous denied');
  assert.equal(b.admin_search_finds_victim, true, 'admin search sanity');
  assert.equal(b.victim_email_returned_to_readonly, true, 'read-only member harvests non-member victim email via searchUsers');
  console.log('AGENT205_CONFIRMED_METHOD_LEVEL boundary=node-vm-real-searchUsers+sanitize+restriction(not-full-meteor-mongo-ddp; rate-limiter code-inspected)');
})().catch(e => { console.error(e); process.exit(1); });
