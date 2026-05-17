/**
 * Markdown → HTML parser.
 * Handles: code blocks, tables, headers, blockquotes, lists,
 *          bold/italic/strikethrough, inline code, links, hr.
 */
export function parseMarkdown(raw: string): string {
  if (!raw) return ''

  // Extract code blocks to protect them from inline processing
  const blocks: Array<{ lang: string; code: string }> = []
  let text = raw.replace(/```(\w*)\n?([\s\S]*?)```/g, (_: string, lang: string, code: string) => {
    const idx = blocks.length
    blocks.push({ lang: lang || 'text', code })
    return `%%CB${idx}%%`
  })

  // Escape HTML
  text = text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')

  // Tables
  text = text.replace(/((?:\|.+\|\n?)+)/g, (table: string) => {
    const rows = table.trim().split('\n').filter(r => r.trim())
    if (rows.length < 2) return table
    const isSep = (r: string) => /^\|[-: |]+\|$/.test(r.trim())
    let html = '<table>'
    let inHead = true
    for (const row of rows) {
      if (isSep(row)) { inHead = false; continue }
      const cells = row.split('|').slice(1, -1)
      const tag = inHead ? 'th' : 'td'
      html += '<tr>' + cells.map((c: string) => `<${tag}>${c.trim()}</${tag}>`).join('') + '</tr>'
      if (inHead) {
        html = html.replace('<table>', '<table><thead>') + '</thead><tbody>'
        inHead = false
      }
    }
    return html + '</tbody></table>'
  })

  // Headers
  text = text
    .replace(/^#### (.+)$/gm, '<h4>$1</h4>')
    .replace(/^### (.+)$/gm, '<h3>$1</h3>')
    .replace(/^## (.+)$/gm, '<h2>$1</h2>')
    .replace(/^# (.+)$/gm, '<h1>$1</h1>')

  // HR
  text = text.replace(/^---+$/gm, '<hr>')

  // Blockquotes
  text = text.replace(/^&gt; (.+)$/gm, '<blockquote>$1</blockquote>')

  // Ordered lists
  text = text.replace(/((?:^\d+\. .+\n?)+)/gm, (block: string) => {
    const items = block.trim().split('\n').map(l => l.replace(/^\d+\. /, ''))
    return '<ol>' + items.map(i => `<li>${i}</li>`).join('') + '</ol>'
  })

  // Unordered lists
  text = text.replace(/((?:^[-*] .+\n?)+)/gm, (block: string) => {
    const items = block.trim().split('\n').map(l => l.replace(/^[-*] /, ''))
    return '<ul>' + items.map(i => `<li>${i}</li>`).join('') + '</ul>'
  })

  // Inline formatting
  text = text
    .replace(/\*\*\*(.+?)\*\*\*/g, '<strong><em>$1</em></strong>')
    .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/\*(.+?)\*/g, '<em>$1</em>')
    .replace(/__(.+?)__/g, '<strong>$1</strong>')
    .replace(/_(.+?)_/g, '<em>$1</em>')
    .replace(/~~(.+?)~~/g, '<del>$1</del>')
    .replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\[(.+?)\]\((.+?)\)/g, (_: string, label: string, url: string) => {
      if (/^javascript:/i.test(url.trim())) return label
      return `<a href="${url}" target="_blank" rel="noopener noreferrer">${label}</a>`
    })

  // Paragraphs
  text = text
    .split('\n\n')
    .map(para => {
      para = para.trim()
      if (!para) return ''
      if (/^<(h[1-6]|ul|ol|table|blockquote|hr|pre|div)/.test(para)) return para
      if (para.startsWith('%%CB')) return para
      return '<p>' + para.replace(/\n/g, '<br>') + '</p>'
    })
    .join('\n')

  // Restore code blocks
  text = text.replace(/%%CB(\d+)%%/g, (_: string, i: string) => {
    const { lang, code } = blocks[parseInt(i)]
    const escaped = code
      .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    return `<div class="code-fence" data-lang="${lang}">
      <div class="code-header">
        <span class="code-lang">${lang}</span>
        <button class="code-copy-btn" data-code="${escaped.replace(/"/g, '&quot;')}">Copy</button>
      </div>
      <pre><code>${escaped}</code></pre>
    </div>`
  })

  return text
}
