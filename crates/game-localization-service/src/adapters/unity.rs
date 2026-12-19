//! Unity 适配器（设计书 §4）：YAML 文本模式（Force Text）String Table。
//!
//! 骨架阶段覆盖官方 Localization Package 的 StringTable `.asset` 文本解析；
//! 二进制序列化模式需 Editor 插件导出（Phase 3），Prefab/Scene 硬编码文案
//! 只做只读发现报告（本骨架不含）。回写为定向 m_Localized 行替换，
//! 其余内容字节级不变（设计书 §4.4，避免整体重序列化产生无关 diff）。

use std::collections::BTreeMap;

use crate::adapters::scan_brace_placeholders;
use crate::domain::{EngineAdapter, GameLocError, GameLocaleUnit, ProtectRules};

/// Unity 适配器（guid 来自对应 `.meta` 文件，由调用方提供）。
pub struct UnityAdapter {
    guid: String,
}

impl UnityAdapter {
    /// 以 StringTable 资产的 GUID 构造（`.meta` 文件的 guid 字段）。
    pub fn new(guid: &str) -> Self {
        Self {
            guid: guid.to_string(),
        }
    }

    fn unit_id(&self, file_id: &str) -> String {
        format!("unity://{}#{}", self.guid, file_id)
    }
}

/// 从 m_Localized 行取值（支持裸值与双引号包裹的单行值）。
fn localized_value(line: &str) -> Option<String> {
    let trimmed = line.trim_start();
    let rest = trimmed.strip_prefix("m_Localized:")?;
    let v = rest.trim();
    if v.starts_with('"') && v.ends_with('"') && v.len() >= 2 {
        Some(v[1..v.len() - 1].replace("\\\"", "\""))
    } else {
        Some(v.to_string())
    }
}

impl EngineAdapter for UnityAdapter {
    fn engine(&self) -> &'static str {
        "unity"
    }

    fn extract(&self, input: &str) -> Result<Vec<GameLocaleUnit>, GameLocError> {
        let mut units = Vec::new();
        let mut table_name = String::new();
        let mut current_id: Option<String> = None;
        for line in input.lines() {
            let trimmed = line.trim_start();
            if let Some(name) = trimmed.strip_prefix("m_Name:") {
                table_name = name.trim().to_string();
            }
            if let Some(id) = trimmed.strip_prefix("- m_Id:") {
                current_id = Some(id.trim().to_string());
            }
            if let Some(value) = localized_value(line) {
                if let Some(id) = current_id.take() {
                    units.push(GameLocaleUnit {
                        unit_id: self.unit_id(&id),
                        source_text: value.clone(),
                        context_hint: table_name.clone(),
                        placeholders: scan_brace_placeholders(&value, "unity_smartformat"),
                        plural: None,
                        ui_constraint: None,
                        rich_text_dialect: "unity_richtext".to_string(),
                        engine_meta: BTreeMap::from([("m_Id".to_string(), id)]),
                    });
                }
            }
        }
        Ok(units)
    }

    fn inject(
        &self,
        input: &str,
        translations: &[(String, String)],
    ) -> Result<String, GameLocError> {
        let mut lines: Vec<String> = input.lines().map(str::to_string).collect();
        let trailing_nl = input.ends_with('\n');
        for (unit_id, translated) in translations {
            let file_id = unit_id
                .strip_prefix(&format!("unity://{}#", self.guid))
                .ok_or_else(|| GameLocError::InvalidUnitId(unit_id.clone()))?;
            let mut found = false;
            let mut in_entry = false;
            for line in lines.iter_mut() {
                let trimmed = line.trim_start();
                if let Some(id) = trimmed.strip_prefix("- m_Id:") {
                    in_entry = id.trim() == file_id;
                }
                if in_entry && trimmed.starts_with("m_Localized:") {
                    let indent = &line[..line.len() - trimmed.len()];
                    *line = format!("{indent}m_Localized: {}", translated.replace('"', "\\\""));
                    found = true;
                    break;
                }
            }
            if !found {
                return Err(GameLocError::InjectTargetNotFound(unit_id.clone()));
            }
        }
        let mut out = lines.join("\n");
        if trailing_nl {
            out.push('\n');
        }
        Ok(out)
    }

    fn protect_rules(&self) -> ProtectRules {
        ProtectRules {
            rich_text_dialect: "unity_richtext".to_string(),
            placeholder_patterns: vec![
                r"\{[^{}]+\}".to_string(),
                r"</?(b|i|color|size|sprite|align|font|material|quad)(=[^>]*)?>".to_string(),
            ],
        }
    }
}
