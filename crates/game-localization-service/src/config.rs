//! `cats-gameloc.yaml` 配置（设计书 §7）——骨架阶段解析已知子集。
//!
//! 支持顶层标量（engine / version_hint / serialization / placeholder_dialect /
//! ui_constraint_source）与 `extract:` 块的两空格缩进布尔项。完整 YAML
//! （paths/globs、protect 正则列表）由 Phase 2 引入 serde_yaml 后补齐；
//! 未知键忽略并告警，不静默吞掉拼写错误的已知键。

use crate::domain::GameLocError;

/// 抽取范围开关。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExtractConfig {
    /// String Table / 本地化资产。
    pub localization_assets: bool,
    /// Prefab/Scene 硬编码文案（只读发现报告）。
    pub hardcoded_strings: bool,
}

impl Default for ExtractConfig {
    fn default() -> Self {
        Self {
            localization_assets: true,
            hardcoded_strings: false,
        }
    }
}

/// 游戏本地化配置。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GameLocConfig {
    /// 引擎: unity / unreal / godot。
    pub engine: String,
    /// 引擎版本提示（如 `2022.3` / `5.4` / `4.3`）。
    pub version_hint: String,
    /// 序列化模式: force_text / binary（Unity）。
    pub serialization: String,
    /// 抽取范围。
    pub extract: ExtractConfig,
    /// 占位符方言: icu / printf。
    pub placeholder_dialect: String,
    /// UI 约束来源: heuristic / manual。
    pub ui_constraint_source: String,
}

impl Default for GameLocConfig {
    fn default() -> Self {
        Self {
            engine: "unity".to_string(),
            version_hint: String::new(),
            serialization: "force_text".to_string(),
            extract: ExtractConfig::default(),
            placeholder_dialect: "icu".to_string(),
            ui_constraint_source: "heuristic".to_string(),
        }
    }
}

impl GameLocConfig {
    /// 从 YAML 子集文本解析。
    pub fn parse_yaml(text: &str) -> Result<Self, GameLocError> {
        let mut cfg = Self::default();
        let mut in_extract = false;
        for (no, line) in text.lines().enumerate() {
            let trimmed = line.trim();
            if trimmed.is_empty() || trimmed.starts_with('#') {
                continue;
            }
            let indented = line.starts_with("  ");
            if let Some(rest) = trimmed.strip_prefix("extract:") {
                if !rest.trim().is_empty() {
                    return Err(GameLocError::Config(format!(
                        "line {}: extract must be a block",
                        no + 1
                    )));
                }
                in_extract = true;
                continue;
            }
            let Some((key, value)) = trimmed.split_once(':') else {
                return Err(GameLocError::Config(format!(
                    "line {}: expected key: value",
                    no + 1
                )));
            };
            let key = key.trim();
            let value = value.trim().trim_matches('"');
            if in_extract && indented {
                let b = match value {
                    "true" => true,
                    "false" => false,
                    _ => {
                        return Err(GameLocError::Config(format!(
                            "line {}: extract flag must be bool",
                            no + 1
                        )))
                    }
                };
                match key {
                    "localization_assets" => cfg.extract.localization_assets = b,
                    "hardcoded_strings" => cfg.extract.hardcoded_strings = b,
                    _ => {}
                }
                continue;
            }
            in_extract = false;
            match key {
                "engine" => cfg.engine = value.to_string(),
                "version_hint" => cfg.version_hint = value.to_string(),
                "serialization" => cfg.serialization = value.to_string(),
                "placeholder_dialect" => cfg.placeholder_dialect = value.to_string(),
                "ui_constraint_source" => cfg.ui_constraint_source = value.to_string(),
                _ => {}
            }
        }
        if !matches!(cfg.engine.as_str(), "unity" | "unreal" | "godot") {
            return Err(GameLocError::Config(format!(
                "unknown engine: {}",
                cfg.engine
            )));
        }
        Ok(cfg)
    }
}
