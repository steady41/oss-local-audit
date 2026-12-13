# frozen_string_literal: true

require 'rails_helper'

RSpec.describe 'Agent145 bookmarks/favourites after block' do
  let(:user) { Fabricate(:user) }
  let(:token) { Fabricate(:accessible_access_token, resource_owner_id: user.id, scopes: 'read read:bookmarks read:favourites read:statuses') }
  let(:headers) { { 'Authorization' => "Bearer #{token.token}" } }
  let(:author) { Fabricate(:account) }
  let(:status) { Fabricate(:status, account: author, visibility: :private, text: 'ZZMARKER145 followers only secret text') }

  def record(results, key, value)
    results[key] = value
    puts "AGENT145_#{key}=#{value}"
  end

  it 'prints booleans for bookmark/favourite visibility after author blocks follower' do
    results = {}

    # B follows A, bookmarks + favourites A's followers-only (private) status while allowed
    user.account.follow!(author)
    Fabricate(:bookmark, account: user.account, status: status)
    Fabricate(:favourite, account: user.account, status: status)

    # Pre-block sanity: B can see marker via bookmarks and direct status
    get '/api/v1/bookmarks', headers: headers
    record(results, 'BOOKMARKS_CODE_PRE_BLOCK', response.status)
    record(results, 'BOOKMARK_MARKER_PRE_BLOCK', response.body.include?('ZZMARKER145'))

    get "/api/v1/statuses/#{status.id}", headers: headers
    record(results, 'DIRECT_CODE_PRE_BLOCK', response.status)

    # A blocks B
    BlockService.new.call(author, user.account)
    record(results, 'BLOCK_CREATED', author.blocking?(user.account))

    # Post-block checks as B
    get '/api/v1/bookmarks', headers: headers
    record(results, 'BOOKMARKS_CODE_AFTER_BLOCK', response.status)
    record(results, 'BOOKMARK_MARKER_AFTER_BLOCK', response.body.include?('ZZMARKER145'))
    record(results, 'BOOKMARK_STATUS_ID_AFTER_BLOCK', response.body.include?(status.id.to_s))

    get "/api/v1/statuses/#{status.id}", headers: headers
    record(results, 'DIRECT_CODE_AFTER_BLOCK', response.status)
    record(results, 'DIRECT_MARKER_AFTER_BLOCK', response.body.include?('ZZMARKER145'))

    get '/api/v1/favourites', headers: headers
    record(results, 'FAVOURITES_CODE_AFTER_BLOCK', response.status)
    record(results, 'FAVOURITE_MARKER_AFTER_BLOCK', response.body.include?('ZZMARKER145'))
    record(results, 'FAVOURITE_STATUS_ID_AFTER_BLOCK', response.body.include?(status.id.to_s))

    begin
      File.write('agent145_results.txt', results.map { |k, v| "AGENT145_#{k}=#{v}" }.join("\n") + "\n")
    rescue StandardError => e
      puts "AGENT145_RESULTS_WRITE_ERROR=#{e.class}"
    end

    # Sanity assertions only (verdict is read from printed booleans, not pass/fail)
    expect(results['BOOKMARK_MARKER_PRE_BLOCK']).to eq(true)
    expect(results['DIRECT_CODE_PRE_BLOCK']).to eq(200)
    expect(results['BOOKMARKS_CODE_AFTER_BLOCK']).to eq(200)
    expect(results['FAVOURITES_CODE_AFTER_BLOCK']).to eq(200)
  end
end
