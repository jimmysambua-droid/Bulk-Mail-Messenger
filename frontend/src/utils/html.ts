/** Escapes text for use inside HTML. */
export function escapeHtml(text: string): string {
  return text.replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`)
}

/** The contents of <body>, or the input when it is a fragment. Parsed inertly: scripts never run. */
export function bodyContent(html: string): string {
  return new DOMParser().parseFromString(html, 'text/html').body.innerHTML
}

/**
 * Builds the document shown in the sandboxed message frame. The frame has no script
 * permission; the policy also stops remote images, which senders use as read receipts.
 */
export function messageDocument(html: string, allowRemoteImages: boolean): string {
  const images = allowRemoteImages ? `${window.location.origin} data: https: http:` : `${window.location.origin} data:`
  return `<!doctype html><html><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; font-src data:; img-src ${images}">
<meta name="referrer" content="no-referrer"><base href="${window.location.origin}/" target="_blank">
<style>body{margin:0;padding:4px 24px 24px;font:15px/1.6 "Segoe UI",system-ui,sans-serif;color:#242424;overflow-wrap:anywhere}img{max-width:100%;height:auto}a{color:#0f6cbd}p{margin:0 0 .75em}pre{white-space:pre-wrap;font-family:inherit}</style>
</head><body>${bodyContent(html)}</body></html>`
}

/** True when the message would load pictures from the internet. */
export function hasRemoteImages(html: string): boolean {
  const body = new DOMParser().parseFromString(html, 'text/html')
  return [...body.images].some((image) => /^(https?:)?\/\//i.test(image.getAttribute('src') ?? ''))
}
