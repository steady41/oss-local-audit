# Agent219 ROMM-C2-VERIFY (agent214 section C2), adapted from upstream
# patterns in tests/endpoints/test_permissions_visibility.py (_make_group,
# READ+WRITE-only group), tests/endpoints/roms/test_files.py (game-file
# delete without DELETE grant -> 403) and tests/endpoints/roms/test_manual.py
# (manual file on disk + RomFile category MANUAL, DELETE manuals/files).
# Candidate outcome is recorded, not asserted; control outcomes are asserted.
# Prints booleans only (AGENT219_RESULTS line).
# Caveat: low impact, narrowed grant only. Default editor already holds
# roms.delete; this needs a custom group with roms.write but no roms.delete.
# Category guard bounds impact to non-GAME sub-files.

from pathlib import Path

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from handler.auth.permissions import resolve_permissions
from handler.database import db_rom_handler, db_user_handler
from handler.database.base_handler import sync_session
from models.permission import (
    PermAction,
    PermEntity,
    PermissionGroup,
    PermissionGroupGrant,
)
from models.platform import Platform
from models.rom import Rom, RomFile, RomFileCategory
from models.user import User
from tests.auth_helpers import bearer, user_headers

PDF_BYTES = b"%PDF-1.4\n%mock pdf\n%%EOF"


def _make_group(name, grants):
    with sync_session.begin() as s:
        group = PermissionGroup(name=name)
        s.add(group)
        s.flush()
        gid = group.id
        for entity, action, own_only in grants:
            s.add(
                PermissionGroupGrant(
                    group_id=gid, entity=entity, action=action, own_only=own_only
                )
            )
    return gid


@pytest.fixture(autouse=True)
def _cleanup_non_system_groups():
    yield
    with sync_session.begin() as s:
        s.query(PermissionGroup).filter(PermissionGroup.system_key.is_(None)).delete(
            synchronize_session="evaluate"
        )


def _add_manual(rom: Rom, folder_on_disk: Path, filename: str):
    manual_dir = folder_on_disk / "manual"
    manual_dir.mkdir(exist_ok=True)
    disk_path = manual_dir / filename
    disk_path.write_bytes(PDF_BYTES)
    rom_file = db_rom_handler.add_rom_file(
        RomFile(
            rom_id=rom.id,
            file_name=filename,
            file_path=f"{rom.full_path}/manual",
            file_size_bytes=len(PDF_BYTES),
            category=RomFileCategory.MANUAL,
        )
    )
    return rom_file, disk_path


def test_agent219_manual_delete_without_roms_delete_grant(
    client: TestClient,
    admin_user: User,
    platform: Platform,
    editor_user: User,
    viewer_user: User,
    viewer_access_token: str,
    game_folder_rom: Rom,
    game_folder_on_disk: Path,
):
    rom = game_folder_rom
    game_file = next(
        f for f in rom.files if f.category == RomFileCategory.GAME
    )

    # Narrowed editor: custom group roms.write WITHOUT roms.delete
    # (pattern from test_permissions_visibility.py:665-684).
    gid_write_only = _make_group(
        "agent219-roms-write-only",
        [
            (PermEntity.ROMS, PermAction.READ, False),
            (PermEntity.ROMS, PermAction.WRITE, False),
        ],
    )
    db_user_handler.update_user(editor_user.id, {"permission_group_id": gid_write_only})
    editor_narrow = db_user_handler.get_user(editor_user.id)
    assert editor_narrow is not None
    narrow_perms = resolve_permissions(editor_narrow)
    has_roms_write = narrow_perms.allows(PermEntity.ROMS, PermAction.WRITE)
    has_roms_delete = narrow_perms.allows(PermEntity.ROMS, PermAction.DELETE)
    narrow_headers = user_headers(editor_narrow)

    # Control 1: game-file DELETE has assert_can(ROMS, DELETE) -> expect 403.
    resp_game = client.delete(
        f"/api/roms/{rom.id}/files/{game_file.id}", headers=narrow_headers
    )
    game_delete_blocked_403 = resp_game.status_code == status.HTTP_403_FORBIDDEN
    game_row_survived = db_rom_handler.get_rom_file_by_id(game_file.id) is not None

    # Control 2: viewer (no ROMS_WRITE) DELETE manual -> expect 403.
    viewer_manual, _viewer_disk = _add_manual(rom, game_folder_on_disk, "viewer.pdf")
    resp_viewer = client.delete(
        f"/api/roms/{rom.id}/manuals/files/{viewer_manual.id}",
        headers=bearer(viewer_access_token),
    )
    viewer_write_denied = resp_viewer.status_code == status.HTTP_403_FORBIDDEN
    viewer_row_survived = (
        db_rom_handler.get_rom_file_by_id(viewer_manual.id) is not None
    )

    # Candidate: narrowed editor DELETE manuals file.
    manual_file, manual_disk = _add_manual(
        rom, game_folder_on_disk, "english.pdf"
    )
    manual_disk_existed_before = manual_disk.exists()
    resp_manual = client.delete(
        f"/api/roms/{rom.id}/manuals/files/{manual_file.id}",
        headers=narrow_headers,
    )
    manual_without_delete_status = resp_manual.status_code
    manual_without_delete_succeeded = (
        resp_manual.status_code == status.HTTP_200_OK
    )
    manual_row_gone = db_rom_handler.get_rom_file_by_id(manual_file.id) is None
    manual_disk_gone = not manual_disk.exists()

    # Control 3: same editor shape WITH roms.delete -> manual delete works.
    gid_delete = _make_group(
        "agent219-roms-write-delete",
        [
            (PermEntity.ROMS, PermAction.READ, False),
            (PermEntity.ROMS, PermAction.WRITE, False),
            (PermEntity.ROMS, PermAction.DELETE, False),
        ],
    )
    db_user_handler.update_user(editor_user.id, {"permission_group_id": gid_delete})
    editor_full = db_user_handler.get_user(editor_user.id)
    assert editor_full is not None
    full_manual, _full_disk = _add_manual(
        rom, game_folder_on_disk, "full.pdf"
    )
    resp_full = client.delete(
        f"/api/roms/{rom.id}/manuals/files/{full_manual.id}",
        headers=user_headers(editor_full),
    )
    manual_with_delete_succeeded = resp_full.status_code == status.HTTP_200_OK
    manual_with_delete_row_gone = (
        db_rom_handler.get_rom_file_by_id(full_manual.id) is None
    )

    print(
        "AGENT219_RESULTS "
        f"has_roms_write={str(has_roms_write).lower()} "
        f"has_roms_delete={str(has_roms_delete).lower()} "
        f"manual_disk_existed_before={str(manual_disk_existed_before).lower()} "
        f"manual_without_delete_status={manual_without_delete_status} "
        f"manual_without_delete_succeeded={str(manual_without_delete_succeeded).lower()} "
        f"manual_row_gone={str(manual_row_gone).lower()} "
        f"manual_disk_gone={str(manual_disk_gone).lower()} "
        f"game_delete_status={resp_game.status_code} "
        f"game_delete_blocked_403={str(game_delete_blocked_403).lower()} "
        f"game_row_survived={str(game_row_survived).lower()} "
        f"manual_with_delete_status={resp_full.status_code} "
        f"manual_with_delete_succeeded={str(manual_with_delete_succeeded).lower()} "
        f"manual_with_delete_row_gone={str(manual_with_delete_row_gone).lower()} "
        f"viewer_delete_status={resp_viewer.status_code} "
        f"viewer_write_denied={str(viewer_write_denied).lower()} "
        f"viewer_row_survived={str(viewer_row_survived).lower()}"
    )

    # Controls only; candidate outcome is recorded above, not asserted.
    assert has_roms_write is True
    assert has_roms_delete is False
    assert manual_disk_existed_before is True
    assert game_delete_blocked_403 is True
    assert game_row_survived is True
    assert viewer_write_denied is True
    assert viewer_row_survived is True
    assert manual_with_delete_succeeded is True
    assert manual_with_delete_row_gone is True
