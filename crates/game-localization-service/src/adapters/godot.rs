//! Godot 适配器（设计书 §6）：gettext `.po` + CSV 翻译表。
//!
//! 三引擎中唯一「抽取→翻译→回写」全自动闭环、无需引擎 Editor 参与的路径。
//! PO 解析为自研最小实现（Rust 生态无 polib；覆盖 msgctxt/msgid/msgid_plural/
//! msgstr[n] 与多行续行），CSV 为带引号的最小解析。

use std::collections::BTreeMap;

use crate::adapters::{scan_brace_placeholders, scan_printf_placeholders};
use crate::domain::{EngineAdapter, GameLocError, GameLocaleUnit, PluralSpec, ProtectRules};
use crate::hash::fnv1a64;

/// Godot 输入模式。
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum GodotMode {
    /// gettext `.po` / `.pot`。
    Po,
    /// CSV 翻译表（首列 key，后续列各语言）。
    Csv,
}

/// Godot 适配器。
pub struct GodotAdapter {
    mode: GodotMode,
    /// CSV 回写目标语言列（Po 模式忽略）。
    target_locale: String,
}

impl GodotAdapter {
    /// gettext 模式。
    pub fn po() -> Self {
        Self {
            mode: GodotMode::Po,
            target_locale: String::new(),
        }
    }

    /// CSV 模式，指定回写目标语言列（如 `zh-Hans`）。
    pub fn csv(target_locale: &str) -> Self {
        Self {
            mode: GodotMode::Csv,
            target_locale: target_locale.to_string(),
        }
    }
}

/// 解析 PO 引号字符串（含续行拼接与转义）。
fn parse_po_string(lines: &[&str], start: usize) -> Result<(String, usize), GameLocError> {
    let mut value = String::new();
    let mut i = start;
    // 首行: 关键字后跟第一个引号串
    let first = lines[i];
    let q = first
        .find('"')
        .ok_or_else(|| GameLocError::Parse(format!("po line {i}: no quoted string")))?;
    let q_end = first.rfind('"').unwrap();
    if q_end <= q {
        return Err(GameLocError::Parse(format!(
            "po line {i}: unterminated quoted string"
        )));
    }
    value.push_str(&unescape_po(&first[q + 1..q_end]));
    i += 1;
    while i < lines.len() {
        let l = lines[i].trim();
        if l.starts_with('"') && l.ends_with('"') && l.len() >= 2 {
            value.push_str(&unescape_po(&l[1..l.len() - 1]));
            i += 1;
        } else {
            break;
        }
    }
    Ok((value, i))
}

fn unescape_po(s: &str) -> String {
    let mut out = String::new();
    let mut chars = s.chars();
    while let Some(ch) = chars.next() {
        if ch == '\\' {
            match chars.next() {
                Some('n') => out.push('\n'),
                Some('t') => out.push('\t'),
                Some('"') => out.push('"'),
                Some('\\') => out.push('\\'),
                Some(other) => {
                    out.push('\\');
                    out.push(other);
                }
                None => out.push('\\'),
            }
        } else {
            out.push(ch);
        }
    }
    out
}

fn escape_po(s: &str) -> String {
    s.replace('\\', "\\\\")
        .replace('"', "\\\"")
        .replace('\n', "\\n")
        .replace('\t', "\\t")
}

/// PO 条目（解析中间态）。
struct PoEntry {
    context: Option<String>,
    msgid: String,
    msgid_plural: Option<String>,
    /// msgstr 行号（singular）或 msgstr[n] 行号列表。
    str_lines: Vec<usize>,
}

fn parse_po(input: &str) -> Result<Vec<PoEntry>, GameLocError> {
    let lines: Vec<&str> = input.lines().collect();
    let mut entries = Vec::new();
    let mut i = 0;
    while i < lines.len() {
        let l = lines[i].trim();
        if l.starts_with("msgctxt ") || l.starts_with("msgid ") {
            let mut context = None;
            if l.starts_with("msgctxt ") {
                let (ctx, next) = parse_po_string(&lines, i)?;
                context = Some(ctx);
                i = next;
            }
            if i >= lines.len() || !lines[i].trim().starts_with("msgid ") {
                return Err(GameLocError::Parse(format!("po line {i}: expected msgid")));
            }
            let (msgid, next) = parse_po_string(&lines, i)?;
            i = next;
            let mut msgid_plural = None;
            if i < lines.len() && lines[i].trim().starts_with("msgid_plural ") {
                let (p, next) = parse_po_string(&lines, i)?;
                msgid_plural = Some(p);
                i = next;
            }
            let mut str_lines = Vec::new();
            while i < lines.len() && lines[i].trim().starts_with("msgstr") {
                str_lines.push(i);
                let (_, next) = parse_po_string(&lines, i)?;
                i = next;
            }
            // 跳过 header 条目（msgid 为空）
            if !msgid.is_empty() {
                entries.push(PoEntry {
                    context,
                    msgid,
                    msgid_plural,
                    str_lines,
                });
            }
        } else {
            i += 1;
        }
    }
    Ok(entries)
}

fn godot_unit_id(context: &str, msgid: &str) -> String {
    format!("godot://{}/{:016x}", context, fnv1a64(msgid.as_bytes()))
}

impl EngineAdapter for GodotAdapter {
    fn engine(&self) -> &'static str {
        "godot"
    }

    fn extract(&self, input: &str) -> Result<Vec<GameLocaleUnit>, GameLocError> {
        match self.mode {
            GodotMode::Po => {
                let entries = parse_po(input)?;
                Ok(entries
                    .into_iter()
                    .map(|e| {
                        let ctx = e.context.clone().unwrap_or_else(|| "default".to_string());
                        let mut placeholders = scan_brace_placeholders(&e.msgid, "icu");
                        placeholders.extend(scan_printf_placeholders(&e.msgid));
                        GameLocaleUnit {
                            unit_id: godot_unit_id(&ctx, &e.msgid),
                            source_text: e.msgid.clone(),
                            context_hint: ctx,
                            placeholders,
                            plural: e.msgid_plural.map(|p| PluralSpec {
                                variable: None,
                                forms: vec![e.msgid.clone(), p],
                            }),
                            ui_constraint: None,
                            rich_text_dialect: "bbcode".to_string(),
                            engine_meta: BTreeMap::from([
                                ("po_msgid".to_string(), e.msgid),
                                ("po_context".to_string(), e.context.unwrap_or_default()),
                            ]),
                        }
                    })
                    .collect())
            }
            GodotMode::Csv => {
                let mut rows = parse_csv(input)?;
                if rows.len() < 2 {
                    return Ok(Vec::new());
                }
                let header = rows.remove(0);
                if header.first().map(String::as_str) != Some("keys") {
                    return Err(GameLocError::Parse(
                        "csv: first header cell must be 'keys'".into(),
                    ));
                }
                Ok(rows
                    .into_iter()
                    .filter(|r| r.len() >= 2 && !r[0].is_empty())
                    .map(|r| {
                        let key = r[0].clone();
                        let source = r[1].clone();
                        let mut placeholders = scan_brace_placeholders(&source, "icu");
                        placeholders.extend(scan_printf_placeholders(&source));
                        GameLocaleUnit {
                            unit_id: format!("godot://csv/{key}"),
                            source_text: source,
                            context_hint: key.clone(),
                            placeholders,
                            plural: None,
                            ui_constraint: None,
                            rich_text_dialect: "none".to_string(),
                            engine_meta: BTreeMap::from([("csv_key".to_string(), key)]),
                        }
                    })
                    .collect())
            }
        }
    }

    fn inject(
        &self,
        input: &str,
        translations: &[(String, String)],
    ) -> Result<String, GameLocError> {
        match self.mode {
            GodotMode::Po => {
                let entries = parse_po(input)?;
                let by_id: BTreeMap<String, &PoEntry> = entries
                    .iter()
                    .map(|e| {
                        let ctx = e.context.clone().unwrap_or_else(|| "default".to_string());
                        (godot_unit_id(&ctx, &e.msgid), e)
                    })
                    .collect();
                let mut lines: Vec<String> = input.lines().map(str::to_string).collect();
                let trailing_nl = input.ends_with('\n');
                for (unit_id, translated) in translations {
                    let e = by_id
                        .get(unit_id)
                        .ok_or_else(|| GameLocError::InjectTargetNotFound(unit_id.clone()))?;
                    if e.msgid_plural.is_some() {
                        // 复数: 译文为 JSON 数组字符串，逐形式写回 msgstr[n]
                        let forms: Vec<String> =
                            serde_json::from_str(translated).map_err(|err| {
                                GameLocError::Parse(format!(
                                    "plural translation must be JSON array: {err}"
                                ))
                            })?;
                        if forms.len() != e.str_lines.len() {
                            return Err(GameLocError::ProtectionViolated(format!(
                                "plural forms count {} != msgstr lines {}",
                                forms.len(),
                                e.str_lines.len()
                            )));
                        }
                        for (idx, line_no) in e.str_lines.iter().enumerate() {
                            lines[*line_no] =
                                format!("msgstr[{idx}] \"{}\"", escape_po(&forms[idx]));
                        }
                    } else {
                        let line_no = e.str_lines.first().ok_or_else(|| {
                            GameLocError::Parse(format!("po entry {unit_id}: no msgstr line"))
                        })?;
                        lines[*line_no] = format!("msgstr \"{}\"", escape_po(translated));
                    }
                }
                let mut out = lines.join("\n");
                if trailing_nl {
                    out.push('\n');
                }
                Ok(out)
            }
            GodotMode::Csv => {
                let mut rows = parse_csv(input)?;
                if rows.is_empty() {
                    return Err(GameLocError::Parse("csv: empty input".into()));
                }
                let header = &mut rows[0];
                let col = match header.iter().position(|h| h == &self.target_locale) {
                    Some(c) => c,
                    None => {
                        header.push(self.target_locale.clone());
                        header.len() - 1
                    }
                };
                let by_key: BTreeMap<String, String> = translations
                    .iter()
                    .map(|(id, t)| {
                        let key = id
                            .strip_prefix("godot://csv/")
                            .ok_or_else(|| GameLocError::InvalidUnitId(id.clone()))?;
                        Ok((key.to_string(), t.clone()))
                    })
                    .collect::<Result<_, GameLocError>>()?;
                for row in rows.iter_mut().skip(1) {
                    if let Some(t) = by_key.get(&row[0]) {
                        while row.len() < col {
                            row.push(String::new());
                        }
                        if row.len() == col {
                            row.push(t.clone());
                        } else {
                            row[col] = t.clone();
                        }
                    }
                }
                let mut out = String::new();
                for row in &rows {
                    out.push_str(
                        &row.iter()
                            .map(|c| csv_cell(c))
                            .collect::<Vec<_>>()
                            .join(","),
                    );
                    out.push('\n');
                }
                Ok(out)
            }
        }
    }

    fn protect_rules(&self) -> ProtectRules {
        ProtectRules {
            rich_text_dialect: "bbcode".to_string(),
            placeholder_patterns: vec![
                r"\{[^{}]+\}".to_string(),
                r"%\d+\$[sdf]|%[sdf]".to_string(),
            ],
        }
    }
}

/// 最小 CSV 解析（双引号包裹、"" 转义、逗号分隔；不支持嵌入换行）。
fn parse_csv(input: &str) -> Result<Vec<Vec<String>>, GameLocError> {
    let mut rows = Vec::new();
    for line in input.lines() {
        if line.trim().is_empty() {
            continue;
        }
        let mut cells = Vec::new();
        let mut cur = String::new();
        let mut in_quotes = false;
        let mut chars = line.chars().peekable();
        while let Some(ch) = chars.next() {
            if in_quotes {
                if ch == '"' {
                    if chars.peek() == Some(&'"') {
                        cur.push('"');
                        chars.next();
                    } else {
                        in_quotes = false;
                    }
                } else {
                    cur.push(ch);
                }
            } else if ch == '"' {
                in_quotes = true;
            } else if ch == ',' {
                cells.push(std::mem::take(&mut cur));
            } else {
                cur.push(ch);
            }
        }
        cells.push(cur);
        rows.push(cells);
    }
    Ok(rows)
}

fn csv_cell(s: &str) -> String {
    if s.contains(',') || s.contains('"') {
        format!("\"{}\"", s.replace('"', "\"\""))
    } else {
        s.to_string()
    }
}
