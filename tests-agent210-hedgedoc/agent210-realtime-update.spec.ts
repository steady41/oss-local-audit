/*
 * SPDX-FileCopyrightText: 2025 The HedgeDoc developers (see AUTHORS file)
 *
 * SPDX-License-Identifier: AGPL-3.0-only
 *
 * Agent210 verify (agent204 §C1), update path: REAL RealtimeConnection +
 * REAL YDocSyncServerAdapter (no adapter mocks). After a service-style
 * downgrade (`connection.acceptEdits = false`, realtime-note.service.ts:174)
 * an incoming NOTE_CONTENT_UPDATE emitted on the connection transporter is
 * gated only by the adapter's acceptEditsProvider, so the marker edit is
 * applied to the shared RealtimeDoc. Control: a fresh connection built with
 * acceptEdits=false drops the same update.
 */
import { describe, it, expect } from '@jest/globals';
import {
  MessageTransporter,
  MessageType,
  MockedBackendTransportAdapter,
  RealtimeDoc,
} from '@hedgedoc/commons';

import { RealtimeConnection } from './realtime-connection';
import { RealtimeNote } from './realtime-note';

const MARKER = 'ZZMARKER210';

function buildConnection(acceptEdits: boolean) {
  const realtimeNote = new RealtimeNote(1, 'base');
  const transporter = new MessageTransporter();
  transporter.setAdapter(new MockedBackendTransportAdapter(''));
  const sut = new RealtimeConnection(transporter, 1, 'editor', 'Editor', 0, realtimeNote, acceptEdits);
  return { realtimeNote, transporter, sut };
}

function markerUpdate(): number[] {
  const clientDoc = new RealtimeDoc();
  clientDoc.getMarkdownContentChannel().insert(0, MARKER);
  const update = clientDoc.encodeStateAsUpdate();
  clientDoc.destroy();
  return update;
}

describe('agent210 realtime update after downgrade', () => {
  it('downgraded editor update is still applied through the stale provider', () => {
    const { realtimeNote, transporter, sut } = buildConnection(true);
    expect(sut.acceptEdits).toBe(true);

    // Exactly realtime-note.service.ts:174 for WRITE -> READ.
    sut.acceptEdits = false;

    transporter.emit(MessageType.NOTE_CONTENT_UPDATE, {
      type: MessageType.NOTE_CONTENT_UPDATE,
      payload: markerUpdate(),
    });

    const content = realtimeNote.getRealtimeDoc().getCurrentContent();
    console.log(
      `AGENT210_UPDATE_RESULTS property_after=${String(sut.acceptEdits)} marker_applied_after_downgrade=${String(content.includes(MARKER))} content=${content}`,
    );
    expect(sut.acceptEdits).toBe(false);
    expect(content).toContain(MARKER);
  });

  it('control: fresh viewer (acceptEdits=false) update is dropped', () => {
    const { realtimeNote, transporter, sut } = buildConnection(false);
    expect(sut.acceptEdits).toBe(false);

    transporter.emit(MessageType.NOTE_CONTENT_UPDATE, {
      type: MessageType.NOTE_CONTENT_UPDATE,
      payload: markerUpdate(),
    });

    const content = realtimeNote.getRealtimeDoc().getCurrentContent();
    console.log(
      `AGENT210_UPDATE_RESULTS fresh_viewer_property=${String(sut.acceptEdits)} fresh_marker_applied=${String(content.includes(MARKER))} content=${content}`,
    );
    expect(content).not.toContain(MARKER);
    expect(content).toBe('base');
  });
});
