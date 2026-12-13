import { getUrlParts, getUrlFromParts, safeImageUrl } from '@automattic/calypso-url';
import { maxWidthPhotonishURL } from './max-width-photonish-url.js';
import { resolveRelativePath } from '../../stubs/url.js';

export function makeImageURLSafe( object, propName, maxWidth, baseURL ) {
	if ( object && object[ propName ] ) {
		const urlParts = getUrlParts( object[ propName ] );
		if ( baseURL && ! urlParts.hostname ) {
			const {
				pathname: basePath,
				protocol: baseProtocol,
				hostname: baseHostname,
			} = getUrlParts( baseURL );
			const resolvedPath = resolveRelativePath( basePath, object[ propName ] );
			object[ propName ] = getUrlFromParts( {
				...urlParts,
				protocol: baseProtocol,
				hostname: baseHostname,
				pathname: resolvedPath,
			} ).href;
		}
		object[ propName ] = safeImageUrl( object[ propName ] );

		if ( maxWidth ) {
			object[ propName ] = maxWidthPhotonishURL( object[ propName ], maxWidth );
		}
	}
}
