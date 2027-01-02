/* Juno OS 1.0 Phase 6.5 — Unified Theme-Adaptive Minimal Inline SVG Liquid Glass Icon Set.
 * Renders folders, files, media, code, archives, drives, and sidebar navigation glyphs
 * seated inside soft, translucent tinted rounded-square glass tiles driven by CSS theme tokens
 * (consistent rounded geometry, 1.5px stroke weight, specular highlight, zero external CDNs).
 */
(function () {
  'use strict';

  const GLYPHS = {
    home: '<path d="M4 10.5L12 4l8 6.5"/><path d="M6.5 9.5V19a1 1 0 0 0 1 1h9a1 1 0 0 0 1-1V9.5"/>',
    folder: '<path d="M3.5 7.5a2 2 0 0 1 2-2h4l2 2h7a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
    downloads: '<path d="M12 4.5v10"/><path d="M8.5 11.5L12 15l3.5-3.5"/><path d="M5 18.5h14"/>',
    documents: '<path d="M7 3.5h6.5L18 8v12a1.5 1.5 0 0 1-1.5 1.5h-9.5A1.5 1.5 0 0 1 5.5 20V5A1.5 1.5 0 0 1 7 3.5z"/><path d="M13.5 3.5V8H18"/><path d="M8.5 12.5h7"/><path d="M8.5 16h5"/>',
    pictures: '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="8.5" cy="9.5" r="1.4"/><path d="M4.5 17l4.5-4.5 3.5 3.5 2.5-2.2L19.5 17"/>',
    music: '<path d="M9 17V6.5l10-2V15"/><circle cx="7" cy="17.5" r="2.2"/><circle cx="17" cy="15.5" r="2.2"/>',
    video: '<rect x="3.5" y="5.5" width="17" height="13" rx="2.5"/><polygon points="10.2,9.2 15.6,12 10.2,14.8"/>',
    code: '<polyline points="8.5 8 4.5 12 8.5 16"/><polyline points="15.5 8 19.5 12 15.5 16"/><line x1="13.5" y1="6.5" x2="10.5" y2="17.5"/>',
    archive: '<rect x="4" y="4.5" width="16" height="15" rx="2.5"/><path d="M4 9.5h16"/><path d="M10.5 13h3"/>',
    drive: '<rect x="3.5" y="6.5" width="17" height="11" rx="2.5"/><path d="M3.5 13.5h17"/><circle cx="16.8" cy="15.5" r="0.8" fill="currentColor" stroke="none"/>',
    usb: '<path d="M12 4v12.5"/><path d="M12 4l-2 2.5h4z"/><circle cx="12" cy="18.2" r="1.8"/><path d="M12 11.5l-4-2V7.5"/><path d="M12 13l4-2V9"/>',
    juno: '<path d="M4.5 16.5C5.2 10.2 8.5 6 12 6s6.8 4.2 7.5 10.5"/><circle cx="12" cy="13.5" r="2.4"/><path d="M6.5 16.5h11"/>',
    file: '<path d="M7 3.5h6.5L18 8v12a1.5 1.5 0 0 1-1.5 1.5h-9.5A1.5 1.5 0 0 1 5.5 20V5A1.5 1.5 0 0 1 7 3.5z"/><path d="M13.5 3.5V8H18"/>',
    share: '<circle cx="17" cy="6" r="2.2"/><circle cx="7" cy="12" r="2.2"/><circle cx="17" cy="18" r="2.2"/><path d="M9 11l6-3.8"/><path d="M9 13l6 3.8"/>',
    trash: '<path d="M5 7h14"/><path d="M9 7V5a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v2"/><path d="M7 7l1 12.5a1.5 1.5 0 0 0 1.5 1.5h5a1.5 1.5 0 0 0 1.5-1.5L17 7"/>'
  };

  function classifyFileKind(name, isDir) {
    if (isDir) return 'folder';
    const low = String(name || '').toLowerCase();
    const dot = low.lastIndexOf('.');
    const ext = dot >= 0 ? low.slice(dot + 1) : '';
    if (['png', 'jpg', 'jpeg', 'webp', 'gif', 'avif', 'svg', 'bmp'].includes(ext)) return 'pictures';
    if (['mp4', 'webm', 'mkv', 'mov', 'avi'].includes(ext)) return 'video';
    if (['mp3', 'wav', 'flac', 'ogg', 'm4a'].includes(ext)) return 'music';
    if (['py', 'rs', 'js', 'ts', 'svelte', 'html', 'css', 'json', 'toml', 'yaml', 'yml', 'sh', 'c', 'cpp', 'h', 'go', 'md'].includes(ext)) return 'code';
    if (['zip', 'tar', 'gz', 'xz', 'zst', '7z', 'rar', 'deb', 'flatpakref'].includes(ext)) return 'archive';
    if (['pdf', 'docx', 'doc', 'txt', 'rtf', 'pptx', 'xlsx', 'csv'].includes(ext)) return 'documents';
    return 'file';
  }

  function renderGlassIconTile(kind, size) {
    const px = Number(size || 28);
    const glyphSize = Math.round(px * 0.56);
    const k = GLYPHS[kind] ? kind : 'file';
    const toneClass = `fg-tone-${k}`;
    return (
      `<span class="juno-glass-tile ${toneClass}" style="width:${px}px;height:${px}px;border-radius:${Math.max(7, Math.round(px * 0.28))}px;" aria-hidden="true">` +
      `<svg viewBox="0 0 24 24" width="${glyphSize}" height="${glyphSize}" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">` +
      GLYPHS[k] +
      `</svg></span>`
    );
  }

  window.junoClassifyFileKind = classifyFileKind;
  window.junoGlassIconTile = renderGlassIconTile;
})();
