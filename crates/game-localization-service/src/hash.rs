//! content_hash：source_text 归一化后哈希，驱动增量抽取（设计书 §10.2）。
//!
//! 骨架阶段用 FNV-1a 64（纯 Rust、零依赖、跨平台确定性）；生产阶段应换
//! SHA-256（防碰撞），接口不变。归一化规则：NFC 等价暂不做（无 unicode
//! 归一化依赖），仅 trim + 连续空白折叠为单空格 + 统一换行。

/// 归一化源文本（trim + 空白折叠 + 换行统一）。
pub fn normalize_source(text: &str) -> String {
    let unified = text.replace("\r\n", "\n").replace('\r', "\n");
    let mut out = String::with_capacity(unified.len());
    let mut in_ws = false;
    for ch in unified.trim().chars() {
        if ch.is_whitespace() {
            if !in_ws && !out.is_empty() {
                out.push(' ');
            }
            in_ws = true;
        } else {
            out.push(ch);
            in_ws = false;
        }
    }
    out
}

/// FNV-1a 64 位哈希（确定性、非加密）。
pub fn fnv1a64(bytes: &[u8]) -> u64 {
    let mut hash: u64 = 0xcbf2_9ce4_8422_2325;
    for b in bytes {
        hash ^= u64::from(*b);
        hash = hash.wrapping_mul(0x0000_0100_0000_01b3);
    }
    hash
}

/// 计算 content_hash（十六进制 16 字符）。
pub fn content_hash(source_text: &str) -> String {
    format!("{:016x}", fnv1a64(normalize_source(source_text).as_bytes()))
}
