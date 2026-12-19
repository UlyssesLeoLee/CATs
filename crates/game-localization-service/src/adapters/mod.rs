//! 引擎适配器实现（infra 层，per 设计书 §2/§12）。
//!
//! 骨架阶段（Sprint 4 T-38）覆盖设计书 §11 Phase 1 的文本路径:
//! - Godot: gettext `.po` + CSV 翻译表（全自动闭环，无需 Editor）
//! - Unity: YAML 文本模式 String Table（Force Text；二进制模式需 Editor 插件，Phase 3）
//! - Unreal: Gather 产物 `.manifest` + `.archive`（JSON 文本；Compile 由客户 CI 执行）
//!
//! 富文本标签保护复用 tag_protector 框架，这里只产出方言规则（protect_rules）。

pub mod godot;
pub mod unity;
pub mod unreal;

use crate::domain::Placeholder;

/// 扫描 ICU-like / SmartFormat / FText 占位符 `{...}`（不含嵌套花括号）。
pub(crate) fn scan_brace_placeholders(text: &str, dialect: &str) -> Vec<Placeholder> {
    let mut out = Vec::new();
    let bytes = text.as_bytes();
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'{' {
            if let Some(end) = text[i + 1..].find('}') {
                let token = &text[i..i + 1 + end + 1];
                // 排除富文本闭合标签误报: {/...} 不是占位符
                if !token.starts_with("{/") {
                    out.push(Placeholder {
                        token: token.to_string(),
                        dialect: dialect.to_string(),
                        offset: Some(i),
                    });
                }
                i += end + 1;
            }
        }
        i += 1;
    }
    out
}

/// 扫描 printf 占位符 `%s` / `%d` / `%f`（含 `%1$s` 位置形式）。
pub(crate) fn scan_printf_placeholders(text: &str) -> Vec<Placeholder> {
    let mut out = Vec::new();
    let bytes = text.as_bytes();
    let mut i = 0;
    while i + 1 < bytes.len() {
        if bytes[i] == b'%' {
            let mut j = i + 1;
            // 位置形式 %N$
            while j < bytes.len() && bytes[j].is_ascii_digit() {
                j += 1;
            }
            if j < bytes.len() && bytes[j] == b'$' {
                j += 1;
            }
            if j < bytes.len() && matches!(bytes[j], b's' | b'd' | b'f') {
                out.push(Placeholder {
                    token: text[i..=j].to_string(),
                    dialect: "printf".to_string(),
                    offset: Some(i),
                });
                i = j;
            }
        }
        i += 1;
    }
    out
}
