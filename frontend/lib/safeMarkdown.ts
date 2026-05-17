import DOMPurify from 'dompurify'
import { parseMarkdown } from './markdown'

const ALLOWED_TAGS = [
  'p', 'br', 'h1', 'h2', 'h3', 'h4', 'strong', 'em', 'del',
  'code', 'pre', 'a', 'ul', 'ol', 'li', 'blockquote', 'hr',
  'table', 'thead', 'tbody', 'tr', 'th', 'td',
  'div', 'span', 'button', 'img',
]

// Note: `style` is intentionally NOT allowed — inline CSS is a vector for
// background-image:url(javascript:…) on older browsers and visual phishing
// (mimicking UI chrome) everywhere. Use classes instead.
const ALLOWED_ATTR = [
  'href', 'class',
  'data-lang', 'data-code', 'data-fill',
  'src', 'alt',
]

// Install once: every <a> that survives sanitization gets target=_blank +
// rel=noopener noreferrer. This prevents tab-nabbing through window.opener
// and removes the need to allow `target` / `rel` in ALLOWED_ATTR (where
// attackers could mix and match them).
let _hooksInstalled = false
function installHooks() {
  if (_hooksInstalled) return
  _hooksInstalled = true
  DOMPurify.addHook('afterSanitizeAttributes', (node) => {
    if (node.nodeName === 'A') {
      node.setAttribute('target', '_blank')
      node.setAttribute('rel', 'noopener noreferrer')
    }
  })
}

// LRU cache to avoid re-parsing identical markdown strings
const _cache = new Map<string, string>()
const _MAX_CACHE = 200

export function safeMarkdown(raw: string): string {
  if (!raw) return ''

  const cached = _cache.get(raw)
  if (cached !== undefined) return cached

  installHooks()
  const html = parseMarkdown(raw)
  const safe = DOMPurify.sanitize(html, {
    ALLOWED_TAGS,
    ALLOWED_ATTR,
    ALLOW_DATA_ATTR: true,
  })

  // Evict oldest entry if cache is full
  if (_cache.size >= _MAX_CACHE) {
    const first = _cache.keys().next().value!
    _cache.delete(first)
  }
  _cache.set(raw, safe)

  return safe
}
