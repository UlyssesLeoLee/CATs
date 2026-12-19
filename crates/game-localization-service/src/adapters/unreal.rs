//! Unreal 适配器（设计书 §5）：对接官方 Gather 产物 `.manifest` + `.archive`。
//!
//! 不重新发明抽取逻辑：manifest（源文本清单）+ archive（原文+译文）均为
//! JSON 文本。回写只改 archive 的 Translation 字段；`.locres` 编译由客户
//! CI 执行 Compile Text（设计书 §5.1，本服务不内嵌 Unreal Editor）。
//!
//! 骨架阶段 JSON 契约（与 UE 原生 INI-like 格式的对齐属 Phase 2）:
//! - manifest: `[{"namespace","key","source","source_location"}]`
//! - archive:  `{"<Namespace>":{"<Key>":{"source":"...","translation":"..."}}}`

use std::collections::BTreeMap;

use serde_json::Value;

use crate::adapters::scan_brace_placeholders;
use crate::domain::{EngineAdapter, GameLocError, GameLocaleUnit, ProtectRules};

/// Unreal 适配器（Gather 产物路径）。
pub struct UnrealAdapter;

impl UnrealAdapter {
    /// 构造。
    pub fn new() -> Self {
        Self
    }
}

impl Default for UnrealAdapter {
    fn default() -> Self {
        Self::new()
    }
}

impl EngineAdapter for UnrealAdapter {
    fn engine(&self) -> &'static str {
        "unreal"
    }

    fn extract(&self, input: &str) -> Result<Vec<GameLocaleUnit>, GameLocError> {
        let manifest: Value = serde_json::from_str(input)
            .map_err(|e| GameLocError::Parse(format!("manifest json: {e}")))?;
        let entries = manifest
            .as_array()
            .ok_or_else(|| GameLocError::Parse("manifest must be a JSON array".into()))?;
        let mut units = Vec::new();
        for entry in entries {
            let ns = entry["namespace"]
                .as_str()
                .ok_or_else(|| GameLocError::Parse("manifest entry missing namespace".into()))?;
            let key = entry["key"]
                .as_str()
                .ok_or_else(|| GameLocError::Parse("manifest entry missing key".into()))?;
            let source = entry["source"]
                .as_str()
                .ok_or_else(|| GameLocError::Parse("manifest entry missing source".into()))?;
            let location = entry["source_location"].as_str().unwrap_or("");
            units.push(GameLocaleUnit {
                unit_id: format!("unreal://{ns}/{key}"),
                source_text: source.to_string(),
                context_hint: location.to_string(),
                placeholders: scan_brace_placeholders(source, "unreal_ftext"),
                plural: None,
                ui_constraint: None,
                rich_text_dialect: "unreal_fstring".to_string(),
                engine_meta: BTreeMap::from([
                    ("namespace".to_string(), ns.to_string()),
                    ("key".to_string(), key.to_string()),
                ]),
            });
        }
        Ok(units)
    }

    fn inject(
        &self,
        input: &str,
        translations: &[(String, String)],
    ) -> Result<String, GameLocError> {
        let mut archive: Value = serde_json::from_str(input)
            .map_err(|e| GameLocError::Parse(format!("archive json: {e}")))?;
        for (unit_id, translated) in translations {
            let rest = unit_id
                .strip_prefix("unreal://")
                .ok_or_else(|| GameLocError::InvalidUnitId(unit_id.clone()))?;
            let (ns, key) = rest
                .split_once('/')
                .ok_or_else(|| GameLocError::InvalidUnitId(unit_id.clone()))?;
            let entry = archive
                .get_mut(ns)
                .and_then(|n| n.get_mut(key))
                .ok_or_else(|| GameLocError::InjectTargetNotFound(unit_id.clone()))?;
            entry["translation"] = Value::String(translated.clone());
        }
        serde_json::to_string_pretty(&archive)
            .map_err(|e| GameLocError::Parse(format!("archive serialize: {e}")))
    }

    fn protect_rules(&self) -> ProtectRules {
        ProtectRules {
            rich_text_dialect: "unreal_fstring".to_string(),
            placeholder_patterns: vec![
                r"\{[A-Za-z_][A-Za-z0-9_]*\}".to_string(),
                r"\|plural\([^)]*\)".to_string(),
            ],
        }
    }
}
