<?php

namespace Tests\Api;

use BookStack\Uploads\Image;
use Tests\TestCase;

class Agent115BookstackC1Test extends TestCase
{
    use TestsApi;

    public function test_draft_attachment_divergence_after_owner_only_transfer()
    {
        $creator = $this->users->editor();
        $owner2 = $this->users->newUser();

        $editorPerms = ['book-view-all', 'page-view-all', 'page-create-all', 'page-update-all', 'attachment-create-all', 'image-create-all', 'access-api'];
        $this->permissions->grantUserRolePermissions($creator, array_merge($editorPerms, ['restrictions-manage-all']));
        $this->permissions->grantUserRolePermissions($owner2, $editorPerms);

        // Creator (== owner) creates a draft page, then an attachment and a gallery image on it.
        $this->actingAs($creator);
        $page = $this->entities->newDraftPage(['name' => 'agent115 draft', 'html' => '<p>ZZMARKER-115-page</p>']);
        $this->assertTrue((bool) $page->draft);
        $this->assertEquals($creator->id, $page->created_by);
        $this->assertEquals($creator->id, $page->owned_by);

        $attachment = $this->files->uploadAttachmentDataToPage($this, $page, 'agent115.txt', 'ZZMARKER-115-content', 'text/plain');
        $this->assertEquals($page->id, $attachment->uploaded_to);

        $imgData = $this->files->uploadGalleryImageToPage($this, $page);
        $image = Image::findOrFail($imgData['response']->id);
        $this->assertEquals($page->id, $image->uploaded_to);

        $pre = $this->actingAs($creator)->get("/attachments/{$attachment->id}");
        $preStatus = $pre->getStatusCode();
        $preMarker = $this->responseHasMarker($pre) ? '1' : '0';

        // Ownership-only transfer to owner2 via the content-permissions API (created_by untouched).
        $this->actingAsForApi($creator);
        $transfer = $this->putJson("/api/content-permissions/page/{$page->id}", ['owner_id' => $owner2->id]);
        $transferStatus = $transfer->getStatusCode();
        $page->refresh();
        $ownedChanged = ($page->owned_by === $owner2->id && $page->created_by === $creator->id) ? '1' : '0';

        // Former creator: attachment download (web) + API image access + draft page view.
        $creatorAttach = $this->actingAs($creator)->get("/attachments/{$attachment->id}");
        $creatorAttachStatus = $creatorAttach->getStatusCode();
        $creatorAttachMarker = $this->responseHasMarker($creatorAttach) ? '1' : '0';

        $this->actingAsForApi($creator);
        $creatorImage = $this->get("/api/image-gallery/{$image->id}/data");
        $creatorImageStatus = $creatorImage->getStatusCode();

        $creatorPage = $this->actingAs($creator)->get($page->getUrl());
        $creatorPageStatus = $creatorPage->getStatusCode();

        // New owner: attachment access + API image access + draft edit attempt.
        $owner2Attach = $this->actingAs($owner2)->get("/attachments/{$attachment->id}");
        $owner2AttachStatus = $owner2Attach->getStatusCode();
        $owner2AttachMarker = $this->responseHasMarker($owner2Attach) ? '1' : '0';

        $this->actingAsForApi($owner2);
        $owner2Image = $this->get("/api/image-gallery/{$image->id}/data");
        $owner2ImageStatus = $owner2Image->getStatusCode();

        $owner2Edit = $this->actingAs($owner2)->get($page->getUrl('/edit'));
        $owner2EditStatus = $owner2Edit->getStatusCode();

        $line = 'AGENT115_RESULTS'
            . ' pre_attach=' . $preStatus . '/' . $preMarker
            . ' transfer=' . $transferStatus
            . ' owned_changed=' . $ownedChanged
            . ' creator_attach=' . $creatorAttachStatus . '/' . $creatorAttachMarker
            . ' creator_image_api=' . $creatorImageStatus
            . ' creator_draft_page=' . $creatorPageStatus
            . ' owner2_attach=' . $owner2AttachStatus . '/' . $owner2AttachMarker
            . ' owner2_image_api=' . $owner2ImageStatus
            . ' owner2_draft_edit=' . $owner2EditStatus;

        fwrite(STDOUT, $line . "\n");
        $outFile = getenv('AGENT115_RESULTS_FILE');
        if ($outFile) {
            file_put_contents($outFile, $line . "\n", FILE_APPEND);
        }

        // Setup sanity only; leak direction is read from the recorded line, not asserted here.
        $this->assertEquals(200, $preStatus, 'pre-transfer creator attachment download should succeed');
        $this->assertEquals('1', $preMarker, 'pre-transfer marker should be present');
        $this->assertEquals(200, $transferStatus, 'owner-only transfer should succeed');
        $this->assertEquals('1', $ownedChanged, 'owned_by should move to owner2 while created_by stays with creator');
    }

    protected function responseHasMarker($resp): bool
    {
        try {
            $content = $resp->streamedContent();
        } catch (\Throwable $e) {
            $content = (string) $resp->getContent();
        }

        return str_contains($content, 'ZZMARKER-115');
    }
}
