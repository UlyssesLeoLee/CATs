//! 契约测试（Sprint 4 T-38 验收：crate skeleton + 契约测试）。
//!
//! 钉住设计书 §3 unit_id 编码规则、§4.4 定向回写字节级保持、
//! §10.2 增量比对语义、§7 配置子集。

use std::collections::BTreeMap;

use game_localization_service::adapters::godot::GodotAdapter;
use game_localization_service::adapters::unity::UnityAdapter;
use game_localization_service::adapters::unreal::UnrealAdapter;
use game_localization_service::config::GameLocConfig;
use game_localization_service::domain::{EngineAdapter, GameLocError};
use game_localization_service::hash::content_hash;
use game_localization_service::incremental::{build_snapshot, diff_snapshots};

const PO: &str = r#"# Godot translation file.
msgid ""
msgstr "Content-Type: text/plain; charset=UTF-8\n"

msgctxt "MainMenu"
msgid "Start Game"
msgstr ""

msgid "Hello {PlayerName}, you have %d items"
msgstr ""

msgid "One item"
msgid_plural "%d items"
msgstr[0] ""
msgstr[1] ""
"#;

#[test]
fn godot_po_extract_unit_id_and_context() {
    let adapter = GodotAdapter::po();
    let units = adapter.extract(PO).unwrap();
    assert_eq!(units.len(), 3, "header 条目（空 msgid）必须跳过");
    assert!(units[0].unit_id.starts_with("godot://MainMenu/"));
    assert_eq!(units[0].source_text, "Start Game");
    assert_eq!(units[0].context_hint, "MainMenu");
    assert!(units[1].unit_id.starts_with("godot://default/"));
    assert_eq!(units[1].placeholders.len(), 2);
    assert_eq!(units[1].placeholders[0].token, "{PlayerName}");
    assert_eq!(units[1].placeholders[1].token, "%d");
    assert_eq!(units[1].rich_text_dialect, "bbcode");
}

#[test]
fn godot_po_plural_spec() {
    let units = GodotAdapter::po().extract(PO).unwrap();
    let plural = units[2]
        .plural
        .as_ref()
        .expect("复数条目必须有 plural_spec");
    assert_eq!(plural.forms, vec!["One item", "%d items"]);
}

#[test]
fn godot_po_inject_roundtrip_preserves_source() {
    let adapter = GodotAdapter::po();
    let units = adapter.extract(PO).unwrap();
    let translations = vec![
        (units[0].unit_id.clone(), "开始游戏".to_string()),
        (
            units[1].unit_id.clone(),
            "你好 {PlayerName}，你有 %d 个物品".to_string(),
        ),
    ];
    let out = adapter.inject(PO, &translations).unwrap();
    assert!(out.contains("msgstr \"开始游戏\""));
    assert!(out.contains("msgstr \"你好 {PlayerName}，你有 %d 个物品\""));
    // 源文本与结构字节级保持
    assert!(out.contains("msgid \"Start Game\""));
    assert!(out.contains("msgctxt \"MainMenu\""));
    assert!(out.contains("msgid_plural \"%d items\""));
    assert!(out.ends_with('\n'));
    // 未翻译条目保持空 msgstr
    assert!(out.contains("msgstr[0] \"\""));
}

#[test]
fn godot_po_plural_inject_json_forms() {
    let adapter = GodotAdapter::po();
    let units = adapter.extract(PO).unwrap();
    let forms = serde_json::to_string(&vec!["一个物品", "%d 个物品"]).unwrap();
    let out = adapter
        .inject(PO, &[(units[2].unit_id.clone(), forms)])
        .unwrap();
    assert!(out.contains("msgstr[0] \"一个物品\""));
    assert!(out.contains("msgstr[1] \"%d 个物品\""));
}

#[test]
fn godot_po_inject_unknown_target_errors() {
    let err = GodotAdapter::po()
        .inject(
            PO,
            &[("godot://nope/deadbeef".to_string(), "x".to_string())],
        )
        .unwrap_err();
    assert!(matches!(err, GameLocError::InjectTargetNotFound(_)));
}

#[test]
fn godot_po_multiline_msgid() {
    let po = "msgid \"\"\n\"Line one \"\n\"Line two\"\nmsgstr \"\"\n";
    let units = GodotAdapter::po().extract(po).unwrap();
    assert_eq!(units[0].source_text, "Line one Line two");
}

const CSV: &str = "keys,en,zh-Hans\nui_start,Start Game,\nui_quit,Quit,退出\n";

#[test]
fn godot_csv_extract_and_inject() {
    let adapter = GodotAdapter::csv("zh-Hans");
    let units = adapter.extract(CSV).unwrap();
    assert_eq!(units.len(), 2);
    assert_eq!(units[0].unit_id, "godot://csv/ui_start");
    assert_eq!(units[0].source_text, "Start Game");
    let out = adapter
        .inject(CSV, &[(units[0].unit_id.clone(), "开始游戏".to_string())])
        .unwrap();
    assert!(out.contains("ui_start,Start Game,开始游戏"));
    assert!(out.contains("ui_quit,Quit,退出"), "未触及行保持原样");
}

#[test]
fn godot_csv_inject_adds_missing_locale_column() {
    let adapter = GodotAdapter::csv("ja");
    let out = adapter
        .inject(
            CSV,
            &[("godot://csv/ui_start".to_string(), "開始".to_string())],
        )
        .unwrap();
    assert!(out.starts_with("keys,en,zh-Hans,ja\n"));
    assert!(out.contains("ui_start,Start Game,,開始"));
}

const UNITY_YAML: &str = r#"%YAML 1.1
%TAG !u! tag:unity3d.com,2011:
--- !u!114 &11400000
MonoBehaviour:
  m_ObjectHideFlags: 0
  m_Name: UITextTable
  m_Entries:
  - m_Id: 1001
    m_Localized: Hello World
    m_Metadata:
      m_Items: []
  - m_Id: 1002
    m_Localized: Press {0} to continue
"#;

#[test]
fn unity_extract_unit_id_format() {
    let adapter = UnityAdapter::new("abc123guid");
    let units = adapter.extract(UNITY_YAML).unwrap();
    assert_eq!(units.len(), 2);
    assert_eq!(units[0].unit_id, "unity://abc123guid#1001");
    assert_eq!(units[0].source_text, "Hello World");
    assert_eq!(units[0].context_hint, "UITextTable");
    assert_eq!(units[1].placeholders[0].token, "{0}");
    assert_eq!(units[1].placeholders[0].dialect, "unity_smartformat");
    assert_eq!(units[0].rich_text_dialect, "unity_richtext");
}

#[test]
fn unity_inject_only_touches_target_line() {
    let adapter = UnityAdapter::new("abc123guid");
    let out = adapter
        .inject(
            UNITY_YAML,
            &[(
                "unity://abc123guid#1001".to_string(),
                "你好世界".to_string(),
            )],
        )
        .unwrap();
    let orig_lines: Vec<&str> = UNITY_YAML.lines().collect();
    let out_lines: Vec<&str> = out.lines().collect();
    assert_eq!(orig_lines.len(), out_lines.len());
    let diffs: Vec<usize> = orig_lines
        .iter()
        .zip(out_lines.iter())
        .enumerate()
        .filter(|(_, (a, b))| a != b)
        .map(|(i, _)| i)
        .collect();
    assert_eq!(diffs.len(), 1, "定向回写只允许改一行");
    assert!(out_lines[diffs[0]].contains("m_Localized: 你好世界"));
}

#[test]
fn unity_inject_missing_entry_errors() {
    let err = UnityAdapter::new("abc123guid")
        .inject(
            UNITY_YAML,
            &[("unity://abc123guid#9999".to_string(), "x".to_string())],
        )
        .unwrap_err();
    assert!(matches!(err, GameLocError::InjectTargetNotFound(_)));
}

const UNREAL_MANIFEST: &str = r#"[
  {"namespace":"UI","key":"StartButton","source":"Start {GameMode}","source_location":"BP_Menu.StartButton.Text"},
  {"namespace":"UI","key":"QuitButton","source":"Quit"}
]"#;

const UNREAL_ARCHIVE: &str = r#"{"UI":{"StartButton":{"source":"Start {GameMode}","translation":""},"QuitButton":{"source":"Quit","translation":""}}}"#;

#[test]
fn unreal_extract_unit_id_and_context() {
    let units = UnrealAdapter::new().extract(UNREAL_MANIFEST).unwrap();
    assert_eq!(units.len(), 2);
    assert_eq!(units[0].unit_id, "unreal://UI/StartButton");
    assert_eq!(units[0].context_hint, "BP_Menu.StartButton.Text");
    assert_eq!(units[0].placeholders[0].token, "{GameMode}");
    assert_eq!(units[0].rich_text_dialect, "unreal_fstring");
}

#[test]
fn unreal_inject_sets_translation_only() {
    let out = UnrealAdapter::new()
        .inject(
            UNREAL_ARCHIVE,
            &[(
                "unreal://UI/StartButton".to_string(),
                "开始 {GameMode}".to_string(),
            )],
        )
        .unwrap();
    let v: serde_json::Value = serde_json::from_str(&out).unwrap();
    assert_eq!(v["UI"]["StartButton"]["translation"], "开始 {GameMode}");
    assert_eq!(
        v["UI"]["StartButton"]["source"], "Start {GameMode}",
        "source 不可变"
    );
    assert_eq!(v["UI"]["QuitButton"]["translation"], "", "未触及条目保持");
}

#[test]
fn content_hash_normalizes_whitespace() {
    assert_eq!(content_hash("Hello  World"), content_hash("Hello World"));
    assert_eq!(content_hash(" Hello World \n"), content_hash("Hello World"));
    assert_ne!(content_hash("Hello World"), content_hash("Hello World!"));
}

#[test]
fn incremental_diff_semantics() {
    let adapter = GodotAdapter::po();
    let units = adapter.extract(PO).unwrap();
    let prev = build_snapshot(&units[..2]); // 上次只有前两条
    let mut prev_changed = prev.clone();
    // 模拟第二条源文本变化: 篡改其 hash
    let id1 = units[1].unit_id.clone();
    prev_changed.insert(id1.clone(), "0000000000000000".to_string());
    // 模拟一条已删除的 unit
    prev_changed.insert(
        "godot://default/deleted".to_string(),
        "ffffffffffffffff".to_string(),
    );
    let diff = diff_snapshots(&units, &prev_changed);
    assert_eq!(diff.added, vec![units[2].unit_id.clone()]);
    assert_eq!(diff.changed, vec![id1]);
    assert_eq!(diff.unchanged, vec![units[0].unit_id.clone()]);
    assert_eq!(diff.orphaned, vec!["godot://default/deleted".to_string()]);
    // 全量相同时: 全部 unchanged
    let same = diff_snapshots(&units, &build_snapshot(&units));
    assert_eq!(same.unchanged.len(), 3);
    assert!(same.added.is_empty() && same.changed.is_empty() && same.orphaned.is_empty());
}

#[test]
fn config_yaml_subset_parse() {
    let yaml = r#"# cats-gameloc.yaml
engine: unity
version_hint: "2022.3"
serialization: force_text
extract:
  localization_assets: true
  hardcoded_strings: false
placeholder_dialect: icu
ui_constraint_source: heuristic
"#;
    let cfg = GameLocConfig::parse_yaml(yaml).unwrap();
    assert_eq!(cfg.engine, "unity");
    assert_eq!(cfg.version_hint, "2022.3");
    assert!(cfg.extract.localization_assets);
    assert!(!cfg.extract.hardcoded_strings);
    let bad = GameLocConfig::parse_yaml("engine: source2\n");
    assert!(matches!(bad, Err(GameLocError::Config(_))));
}

#[test]
fn protect_rules_dialects() {
    assert_eq!(
        GodotAdapter::po().protect_rules().rich_text_dialect,
        "bbcode"
    );
    assert_eq!(
        UnityAdapter::new("g").protect_rules().rich_text_dialect,
        "unity_richtext"
    );
    assert_eq!(
        UnrealAdapter::new().protect_rules().rich_text_dialect,
        "unreal_fstring"
    );
    // 占位符模式非空（tag_protector 接线用）
    assert!(!UnityAdapter::new("g")
        .protect_rules()
        .placeholder_patterns
        .is_empty());
}

#[test]
fn engine_meta_is_opaque_passthrough() {
    let units = UnityAdapter::new("g").extract(UNITY_YAML).unwrap();
    let meta: &BTreeMap<String, String> = &units[0].engine_meta;
    assert_eq!(meta.get("m_Id").map(String::as_str), Some("1001"));
}
