//! Minimalist `1.25px` thin-line monochrome SVG icons for Juno OS Liquid Glass chrome.

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum IconKind {
    CommandPanel,
    Browser,
    Terminal,
    Devifer,
    Lock,
    Settings,
    Bell,
    Minimize,
    Maximize,
    Close,
    Play,
    Power,
    Restart,
    Folder,
}

/// Build an inline SVG string with `1.25px` thin-line stroke colored to `stroke_hex`.
pub fn icon_svg(kind: IconKind, stroke_hex: &str) -> String {
    let body = match kind {
        IconKind::CommandPanel => {
            r#"<rect x="3.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.8"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.8"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.8"/>"#
        }
        IconKind::Browser => {
            r#"<circle cx="12" cy="12" r="8.5"/><path d="M3.8 12h16.4"/><path d="M12 3.5a12.5 12.5 0 0 1 0 17"/><path d="M12 3.5a12.5 12.5 0 0 0 0 17"/>"#
        }
        IconKind::Terminal => {
            r#"<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M7.5 10l3 2.5-3 2.5"/><path d="M13 15h3.5"/>"#
        }
        IconKind::Devifer => {
            r#"<path d="M3.5 6.5a2 2 0 0 1 2-2h4.2l1.8 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/><path d="M9.5 12.5l-2 1.8 2 1.8"/><path d="M14.5 12.5l2 1.8-2 1.8"/>"#
        }
        IconKind::Lock => {
            r#"<rect x="5" y="11" width="14" height="9.5" rx="2.2"/><path d="M8.2 11V8a3.8 3.8 0 0 1 7.6 0v3"/>"#
        }
        IconKind::Settings => {
            r#"<circle cx="12" cy="12" r="3"/><path d="M12 3.2v2.1M12 18.7v2.1M3.2 12h2.1M18.7 12h2.1M5.8 5.8l1.5 1.5M16.7 16.7l1.5 1.5M18.2 5.8l-1.5 1.5M7.3 16.7l-1.5 1.5"/>"#
        }
        IconKind::Bell => {
            r#"<path d="M6.5 15.5h11l-1.2-1.8V10a4.3 4.3 0 0 0-8.6 0v3.7z"/><path d="M10.2 18.2a2 2 0 0 0 3.6 0"/>"#
        }
        IconKind::Minimize => r#"<path d="M6 12h12"/>"#,
        IconKind::Maximize => r#"<rect x="6" y="6" width="12" height="12" rx="1.6"/>"#,
        IconKind::Close => r#"<path d="M6.5 6.5l11 11M17.5 6.5l-11 11"/>"#,
        IconKind::Play => r#"<polygon points="7.5,5.5 18.5,12 7.5,18.5"/>"#,
        IconKind::Power => r#"<path d="M12 4.2v7.2"/><path d="M7.2 7.2a6.8 6.8 0 1 0 9.6 0"/>"#,
        IconKind::Restart => {
            r#"<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>"#
        }
        IconKind::Folder => {
            r#"<path d="M3.5 6.5a2 2 0 0 1 2-2h4.2l1.8 2h7a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>"#
        }
    };
    format!(
        r#"<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{stroke_hex}" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round">{body}</svg>"#
    )
}
