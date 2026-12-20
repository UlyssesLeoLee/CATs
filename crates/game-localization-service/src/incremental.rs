//! 增量抽取（设计书 §10.2）：content_hash 比对上次快照，仅变化/新增进入
//! 本次翻译任务；源文本已删除的 unit 标记 orphaned（宽限期人工确认，
//! 不物理删除，防配置临时改动误判丢历史译文）。

use std::collections::BTreeMap;

use serde::Serialize;

use crate::domain::GameLocaleUnit;
use crate::hash::content_hash;

/// 增量比对结果（Sprint 5 T-41 起随 extract/diff 响应序列化输出）。
#[derive(Debug, Clone, Default, PartialEq, Eq, Serialize)]
pub struct IncrementalDiff {
    /// 新增 unit_id（上次快照没有）。
    pub added: Vec<String>,
    /// content_hash 变化的 unit_id（需重译）。
    pub changed: Vec<String>,
    /// 未变化 unit_id（沿用既有 TM 精确匹配结果）。
    pub unchanged: Vec<String>,
    /// 上次有、本次抽取消失的 unit_id（标记 orphaned，宽限期保留）。
    pub orphaned: Vec<String>,
}

/// 比对本次抽取与上次快照（unit_id → content_hash）。
pub fn diff_snapshots(
    current: &[GameLocaleUnit],
    previous: &BTreeMap<String, String>,
) -> IncrementalDiff {
    let mut diff = IncrementalDiff::default();
    let mut seen: BTreeMap<String, String> = BTreeMap::new();
    for unit in current {
        let hash = content_hash(&unit.source_text);
        match previous.get(&unit.unit_id) {
            None => diff.added.push(unit.unit_id.clone()),
            Some(old) if *old == hash => diff.unchanged.push(unit.unit_id.clone()),
            Some(_) => diff.changed.push(unit.unit_id.clone()),
        }
        seen.insert(unit.unit_id.clone(), hash);
    }
    for id in previous.keys() {
        if !seen.contains_key(id) {
            diff.orphaned.push(id.clone());
        }
    }
    diff
}

/// 从一组 unit 构建快照（unit_id → content_hash），供下次比对。
pub fn build_snapshot(units: &[GameLocaleUnit]) -> BTreeMap<String, String> {
    units
        .iter()
        .map(|u| (u.unit_id.clone(), content_hash(&u.source_text)))
        .collect()
}
