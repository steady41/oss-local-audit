/*
 * SPDX-FileCopyrightText: 2025 The HedgeDoc developers (see AUTHORS file)
 *
 * SPDX-License-Identifier: AGPL-3.0-only
 *
 * Agent210 verify (agent204 §C1): RealtimeConnection builds its YDoc-sync and
 * user-status adapters with `() => acceptEdits` (realtime-connection.ts:50,61),
 * capturing the constructor parameter. RealtimeNoteService permission-change
 * handling only assigns `connection.acceptEdits = level > READ`
 * (realtime-note.service.ts:174). This spec captures the real providers given
 * to both adapters, then performs exactly that property assignment and
 * re-invokes the providers.
 * Control: a fresh connection constructed with acceptEdits=false must report
 * provider=false. DENY (disconnect at realtime-note.service.ts:171-172) is
 * not exercised here; it is covered by upstream realtime-note.service.spec.ts
 * "should close the connection for removed connection", run as sanity in CI.
 */
import { describe, it, expect, beforeEach, afterEach, jest } from '@jest/globals';
import {
  MessageTransporter,
  MockedBackendTransportAdapter,
  YDocSyncServerAdapter,
} from '@hedgedoc/commons';
import * as HedgeDocCommonsModule from '@hedgedoc/commons';
import { FieldNameUser, User } from '@hedgedoc/database';
import { Mock } from 'ts-mockery';

import { RealtimeConnection } from './realtime-connection';
import { RealtimeNote } from './realtime-note';
import { RealtimeUserStatusAdapter } from './realtime-user-status-adapter';
import * as RealtimeUserStatusModule from './realtime-user-status-adapter';

jest.mock('../../users/random-word-lists/name-randomizer');
jest.mock('./realtime-user-status-adapter');
jest.mock(
  '@hedgedoc/commons',
  () =>
    ({
      ...jest.requireActual('@hedgedoc/commons'),
      // oxlint-disable-next-line @typescript-eslint/naming-convention
      YDocSyncServerAdapter: jest.fn(() => Mock.of<YDocSyncServerAdapter>({})),
    }) as Record<string, unknown>,
);

describe('agent210 stale acceptEdits provider', () => {
  let mockedRealtimeNote: RealtimeNote;
  let mockedUser: User;
  let mockedMessageTransporter: MessageTransporter;

  beforeEach(() => {
    mockedRealtimeNote = new RealtimeNote(1, '');
    mockedUser = Mock.of<User>({
      [FieldNameUser.id]: 0,
      [FieldNameUser.username]: 'mocked-user-name',
      [FieldNameUser.displayName]: 'mockedDisplayName',
      [FieldNameUser.authorStyle]: 42,
    });
    mockedMessageTransporter = new MessageTransporter();
    mockedMessageTransporter.setAdapter(new MockedBackendTransportAdapter(''));
  });

  afterEach(() => {
    jest.resetAllMocks();
    jest.resetModules();
  });

  function buildCapturingProviders(initialAcceptEdits: boolean) {
    let syncProvider: (() => boolean) | undefined;
    let cursorProvider: (() => boolean) | undefined;

    jest
      .spyOn(HedgeDocCommonsModule, 'YDocSyncServerAdapter')
      .mockImplementation((messageTransporter, doc, acceptEditsProvider) => {
        expect(messageTransporter).toBe(mockedMessageTransporter);
        expect(doc).toBe(mockedRealtimeNote.getRealtimeDoc());
        syncProvider = acceptEditsProvider;
        return Mock.of<YDocSyncServerAdapter>({});
      });

    jest
      .spyOn(RealtimeUserStatusModule, 'RealtimeUserStatusAdapter')
      .mockImplementation(
        (username, displayName, authorStyle, otherAdapterCollector, messageTransporter, acceptCursorUpdateProvider) => {
          expect(username).toBe(mockedUser[FieldNameUser.username]);
          expect(displayName).toBe(mockedUser[FieldNameUser.displayName]);
          expect(authorStyle).toBe(mockedUser[FieldNameUser.authorStyle]);
          expect(otherAdapterCollector()).toStrictEqual([]);
          expect(messageTransporter).toBe(mockedMessageTransporter);
          cursorProvider = acceptCursorUpdateProvider;
          return Mock.of<RealtimeUserStatusAdapter>({});
        },
      );

    const sut = new RealtimeConnection(
      mockedMessageTransporter,
      mockedUser[FieldNameUser.id],
      mockedUser[FieldNameUser.username],
      mockedUser[FieldNameUser.displayName],
      mockedUser[FieldNameUser.authorStyle],
      mockedRealtimeNote,
      initialAcceptEdits,
    );
    return { sut, syncProvider, cursorProvider };
  }

  it('provider stays stale-true after service-style downgrade (property=false)', () => {
    const { sut, syncProvider, cursorProvider } = buildCapturingProviders(true);

    console.log(
      `AGENT210_RESULTS provider_before=${String(syncProvider?.())} cursor_before=${String(cursorProvider?.())} property_before=${String(sut.acceptEdits)}`,
    );
    expect(syncProvider?.()).toBe(true);
    expect(cursorProvider?.()).toBe(true);
    expect(sut.acceptEdits).toBe(true);

    // Exactly realtime-note.service.ts:174 for a WRITE->READ downgrade.
    sut.acceptEdits = false;

    console.log(
      `AGENT210_RESULTS provider_after_downgrade=${String(syncProvider?.())} cursor_after_downgrade=${String(cursorProvider?.())} property_after=${String(sut.acceptEdits)}`,
    );
    expect(sut.acceptEdits).toBe(false);
    // Bug assertion: providers still report the constructor-time value.
    expect(syncProvider?.()).toBe(true);
    expect(cursorProvider?.()).toBe(true);
  });

  it('control: fresh viewer connection acceptEdits=false provider=false', () => {
    const { sut, syncProvider, cursorProvider } = buildCapturingProviders(false);

    console.log(
      `AGENT210_RESULTS fresh_viewer_provider=${String(syncProvider?.())} fresh_viewer_cursor=${String(cursorProvider?.())} fresh_viewer_property=${String(sut.acceptEdits)}`,
    );
    expect(sut.acceptEdits).toBe(false);
    expect(syncProvider?.()).toBe(false);
    expect(cursorProvider?.()).toBe(false);
  });
});
