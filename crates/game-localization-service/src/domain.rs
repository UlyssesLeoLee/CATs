//! 领域模型与端口（per CATs-DD-MOD-003 §2/§3）。
//!
//! `GameLocaleUnit` 是与引擎无关的统一中间表示；三引擎差异收敛在
//! `EngineAdapter` 实现内部（extract / inject / protect_rules）。
//! 字符串进入统一模型后，TM/术语/AI 翻译/QA 复用 translation-core 管线，
//! 不为游戏本地化另建平行流水线。

use std::collections::BTreeMap;

use serde::{Deserialize, Serialize};

/// 占位符（`{0}` / `%s` / `{playerName}` 等），翻译中必须原样保留。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct Placeholder {
    /// 原文中的字面形式，如 `{PlayerName}` / `%s` / `{0}`。
    pub token: String,
    /// 语法方言: `icu` / `printf` / `unity_smartformat` / `unreal_ftext`。
    pub dialect: String,
    /// 在 source_text 中的字节偏移（可选，供保护校验）。
    pub offset: Option<usize>,
}

/// 复数规则（ICU MessageFormat / gettext plural forms 的统一描述）。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct PluralSpec {
    /// 复数变量名（gettext 无变量名时为 None）。
    pub variable: Option<String>,
    /// 各复数类别的原文形式（gettext: msgid / msgid_plural）。
    pub forms: Vec<String>,
}

/// UI 空间约束（引擎侧可选提供；启发式溢出检测用，非精确渲染裁决）。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct UiConstraint {
    /// 显示区域像素宽。
    pub max_width_px: Option<u32>,
    /// 显示区域像素高。
    pub max_height_px: Option<u32>,
    /// 最大字符数。
    pub max_chars: Option<u32>,
}

/// 统一中间表示（per 设计书 §3 protobuf 消息的 Rust 领域对应）。
#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct GameLocaleUnit {
    /// 引擎内唯一定位符: `unity://{guid}#{fileID}` / `unreal://{Namespace}/{Key}`
    /// / `godot://{pot_context}/{msgid_hash}`。
    pub unit_id: String,
    /// 待译原文。
    pub source_text: String,
    /// 上下文提示（变量名/对象路径/UI 组件名），供 AI 网关注入 prompt。
    pub context_hint: String,
    /// 占位符清单。
    pub placeholders: Vec<Placeholder>,
    /// 复数规则（无复数时为 None）。
    pub plural: Option<PluralSpec>,
    /// UI 约束（引擎未提供时为 None）。
    pub ui_constraint: Option<UiConstraint>,
    /// 富文本方言: `unity_richtext` / `unreal_fstring` / `bbcode` / `none`。
    pub rich_text_dialect: String,
    /// Adapter 私有回写元数据，不透明透传（设计书 §3 关键取舍：不通用化）。
    pub engine_meta: BTreeMap<String, String>,
}

/// 标签/占位符保护规则（protect_rules 产物；tag_protector 扩展方言用）。
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProtectRules {
    /// 富文本方言名。
    pub rich_text_dialect: String,
    /// 占位符字面模式的正则字符串（由 tag_protector 编译执行）。
    pub placeholder_patterns: Vec<String>,
}

/// 引擎适配器端口（依赖倒置：domain 定义，infra 实现）。
///
/// 同步 trait：解析是 CPU 密集文本处理，无 IO；私有化部署时 Adapter
/// 可编译进客户本地 CLI（设计书 §10.3 本地解析模式），不依赖服务端私有服务。
pub trait EngineAdapter {
    /// 引擎名（`unity` / `unreal` / `godot`）。
    fn engine(&self) -> &'static str;

    /// 从引擎文本产物抽取统一单元。`input` 为文件内容（多文件引擎由调用方拼接/分次调用）。
    fn extract(&self, input: &str) -> Result<Vec<GameLocaleUnit>, GameLocError>;

    /// 把译文定向写回原文本产物，保持其余内容字节级不变（设计书 §4.4）。
    /// `translations`: (unit_id, translated_text)。
    fn inject(
        &self,
        input: &str,
        translations: &[(String, String)],
    ) -> Result<String, GameLocError>;

    /// 该引擎的保护规则（富文本方言 + 占位符模式）。
    fn protect_rules(&self) -> ProtectRules;
}

/// 领域错误。
#[derive(Debug, thiserror::Error)]
pub enum GameLocError {
    /// 输入格式不符合该引擎的文本契约。
    #[error("parse error: {0}")]
    Parse(String),
    /// unit_id 不符合引擎编码规则。
    #[error("invalid unit_id: {0}")]
    InvalidUnitId(String),
    /// 回写时找不到目标条目。
    #[error("inject target not found: {0}")]
    InjectTargetNotFound(String),
    /// 译文破坏了占位符/标签保护约束。
    #[error("protection violated: {0}")]
    ProtectionViolated(String),
    /// 配置不合法。
    #[error("config error: {0}")]
    Config(String),
}
