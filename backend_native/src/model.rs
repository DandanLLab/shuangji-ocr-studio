//! SJRP v1 运行时模型包加载与原生原型余弦检索。
//!
//! 读取 `web/big_model_runtime.bin.gz`（gzip 包：12 字节头 + 头部 JSON + 原型字节/范数），
//! 不依赖 Node/Python/JS 引擎；内存里保留解压后的原始字节并只建轻量索引。
use crate::accel::{plugin_score_group, AccelRuntime};
use flate2::read::GzDecoder;
use rayon::prelude::*;
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::fs::File;
use std::io::{BufReader, Read};
use std::path::Path;
use std::sync::Arc;

#[derive(Debug, Deserialize)]
struct PackHeader {
    #[allow(dead_code)]
    format: Option<String>,
    #[allow(dead_code)]
    version: Option<u32>,
    meta: MetaHeader,
    model: ModelHeader,
}

#[derive(Debug, Deserialize)]
struct MetaHeader {
    #[serde(default)]
    name: Option<String>,
    charset: String,
    #[serde(default)]
    #[allow(dead_code)]
    feature: serde_json::Value,
}

#[derive(Debug, Deserialize)]
struct ModelHeader {
    name: String,
    fw: usize,
    fh: usize,
    #[serde(rename = "D")]
    dim: usize,
    #[serde(rename = "C")]
    charset_count: usize,
    lists: Vec<ListMeta>,
    #[serde(rename = "extraLists", default)]
    extra_lists: Vec<ExtraListMeta>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct ListMeta {
    name: String,
    #[serde(rename = "C")]
    count: usize,
    offset_bytes: u64,
    len_bytes: u64,
    offset_norms: u64,
    len_norms: u64,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "camelCase")]
struct ExtraListMeta {
    name: String,
    #[serde(default)]
    expert_type: Option<String>,
    #[serde(rename = "C")]
    count: usize,
    offset_idxs: u64,
    len_idxs: u64,
    offset_bytes: u64,
    len_bytes: u64,
    offset_norms: u64,
    len_norms: u64,
}

#[derive(Debug, Clone, Serialize)]
pub struct Candidate {
    pub char: String,
    pub score: f32,
    pub group: String,
}

#[derive(Debug, Clone)]
pub struct Prediction {
    pub candidates: Vec<Candidate>,
    pub provider_used: String,
    pub fallback_notes: Vec<String>,
}

pub struct Group {
    name: String,
    indices: Option<Vec<u32>>, // extra 列表：行号 → 主字符表下标
    bytes_start: usize,
    norms: Vec<f32>,
    count: usize,
    #[allow(dead_code)]
    extra: bool,
}

pub struct ModelEngine {
    pub name: String,
    pub charset: Vec<char>,
    pub dim: usize,
    pub fw: usize,
    pub fh: usize,
    pub extras: Vec<String>,
    pub groups: Vec<Group>,
    data: Vec<u8>,
    pub accel: Arc<AccelRuntime>,
    pub model_path: String,
}

impl ModelEngine {
    pub fn load(path: &Path, accel: Arc<AccelRuntime>) -> Result<Self, String> {
        let f = File::open(path).map_err(|e| format!("打开模型包失败 {}：{e}", path.display()))?;
        let mut dec = GzDecoder::new(BufReader::new(f));
        let mut pack = Vec::with_capacity(300 * 1024 * 1024);
        dec.read_to_end(&mut pack).map_err(|e| format!("解压模型包失败：{e}"))?;
        if pack.len() < 12 || &pack[0..4] != b"SJRP" {
            return Err("模型包不是 SJRP 格式（请先运行 node tools/build_runtime_pack.mjs）".to_string());
        }
        let ver = u32::from_le_bytes(pack[4..8].try_into().unwrap());
        if ver != 1 {
            return Err(format!("不支持的 SJRP 版本：{ver}"));
        }
        let header_len = u32::from_le_bytes(pack[8..12].try_into().unwrap()) as usize;
        if pack.len() < 12 + header_len {
            return Err("模型包头长度越界".to_string());
        }
        let header: PackHeader = serde_json::from_slice(&pack[12..12 + header_len])
            .map_err(|e| format!("解析模型包头失败：{e}"))?;
        let data_base = 12 + header_len;
        let mut charset: Vec<char> = header.meta.charset.chars().collect();
        if charset.len() < header.model.charset_count {
            return Err(format!(
                "字符表长度不足：charset={} < C={}",
                charset.len(),
                header.model.charset_count
            ));
        }
        charset.truncate(header.model.charset_count);
        let dim = header.model.dim;
        if dim == 0 || dim != header.model.fw * header.model.fh {
            return Err(format!("模型维度非法：D={dim}, fw={}, fh={}", header.model.fw, header.model.fh));
        }

        let mut groups: Vec<Group> = Vec::new();
        let mut main_rows: Option<usize> = None;
        for lm in &header.model.lists {
            if lm.name != "centroid" {
                continue;
            }
            let count = lm.count.min(charset.len());
            let need_bytes = count.checked_mul(dim).ok_or("模型字节数溢出")?;
            if lm.len_bytes as usize != need_bytes || lm.len_norms as usize != count * 4 {
                return Err(format!("主列表 {} 长度不一致", lm.name));
            }
            let bs = data_base
                .checked_add(lm.offset_bytes as usize)
                .ok_or("模型偏移溢出")?;
            let ns = data_base
                .checked_add(lm.offset_norms as usize)
                .ok_or("模型偏移溢出")?;
            if bs + need_bytes > pack.len() || ns + count * 4 > pack.len() {
                return Err(format!("主列表 {} 数据越界", lm.name));
            }
            let norms = decode_norms(&pack, ns, count)?;
            groups.push(Group {
                name: format!("通用大模型主库 · {}", header.model.name),
                indices: None,
                bytes_start: bs,
                norms,
                count,
                extra: false,
            });
            main_rows = Some(count);
        }
        if main_rows.is_none() {
            return Err("运行时模型包缺少主列表 centroid".to_string());
        }
        let mut extras = Vec::new();
        for (i, ex) in header.model.extra_lists.iter().enumerate() {
            // 专家列表有自己的行数与字符索引映射（idx 指向全局 charset）；C 是专家行数，不能按主字符表长度截断。
            let count = ex.count;
            let need_bytes = count.checked_mul(dim).ok_or("专家字节数溢出")?;
            if ex.len_bytes as usize != need_bytes || ex.len_norms as usize != count * 4 {
                return Err(format!("专家列表 {} 长度不一致", ex.name));
            }
            let bs = data_base
                .checked_add(ex.offset_bytes as usize)
                .ok_or("专家偏移溢出")?;
            let ns = data_base
                .checked_add(ex.offset_norms as usize)
                .ok_or("专家范数偏移溢出")?;
            if bs + need_bytes > pack.len() || ns + count * 4 > pack.len() {
                return Err(format!("专家列表 {} 数据越界", ex.name));
            }
            let norms = decode_norms(&pack, ns, count)?;
            let idx_count = (ex.len_idxs as usize) / 4;
            if idx_count < count {
                return Err(format!("专家列表 {} 索引数量不足：{idx_count} < {count}", ex.name));
            }
            let is = data_base
                .checked_add(ex.offset_idxs as usize)
                .ok_or("专家索引偏移溢出")?;
            if is.checked_add(count * 4).map(|end| end > pack.len()).unwrap_or(true) {
                return Err(format!("专家列表 {} 索引越界", ex.name));
            }
            let mut indices = Vec::with_capacity(count);
            for r in 0..count {
                let p = is + r * 4;
                let idx = u32::from_le_bytes(pack[p..p + 4].try_into().unwrap());
                if idx as usize >= charset.len() {
                    return Err(format!("专家列表 {} 第 {r} 行字符下标越界", ex.name));
                }
                indices.push(idx);
            }
            let _ = (&ex.expert_type, i);
            extras.push(ex.name.clone());
            groups.push(Group {
                name: ex.name.clone(),
                indices: Some(indices),
                bytes_start: bs,
                norms,
                count,
                extra: true,
            });
        }
        let name = if header.model.name.is_empty() {
            header.meta.name.unwrap_or_else(|| "通用字形模型".to_string())
        } else {
            header.model.name
        };
        Ok(Self {
            name,
            charset,
            dim,
            fw: header.model.fw,
            fh: header.model.fh,
            extras,
            groups,
            data: pack,
            accel,
            model_path: path.to_string_lossy().to_string(),
        })
    }

    pub fn group_count(&self) -> usize {
        self.groups.len()
    }

    pub fn model_bytes(&self) -> usize {
        self.data.len()
    }

    pub fn predict_feature(&self, q: &[f32], topk: usize) -> Result<Prediction, String> {
        self.predict_feature_parallel(q, topk, true)
    }

    pub fn predict_feature_parallel(&self, q: &[f32], topk: usize, inner_parallel: bool) -> Result<Prediction, String> {
        if q.len() != self.dim {
            return Err(format!("特征维度不匹配：{} != {}", q.len(), self.dim));
        }
        let wide = topk.max(40);
        let use_plugin = if let Some(pl) = &self.accel.plugin {
            self.accel.active_provider == pl.provider_label
        } else {
            false
        };
        let mut best: HashMap<char, Candidate> = HashMap::new();
        let mut fallback_notes: Vec<String> = Vec::new();
        let mut provider_used = "cpu-rust".to_string();
        let mut used_plugin = false;

        for g in &self.groups {
            let mut scored: Option<Vec<(f32, u32)>> = None;
            if use_plugin {
                if let Some(pl) = self.accel.plugin.as_deref() {
                    let bytes = &self.data[g.bytes_start..g.bytes_start + g.count * self.dim];
                    match plugin_score_group(pl, q, bytes, &g.norms, g.count, self.dim, wide.min(g.count)) {
                        Ok(v) => {
                            scored = Some(v);
                            used_plugin = true;
                        }
                        Err(e) => {
                            fallback_notes.push(format!("{} 插件评分失败并回退 CPU：{e}", g.name));
                        }
                    }
                }
            }
            let rows = match scored {
                Some(v) => v,
                None => score_group_cpu(self, g, q, wide, inner_parallel),
            };
            for (score, row) in rows {
                let r = row as usize;
                let ch = if let Some(idxs) = &g.indices {
                    match idxs.get(r).and_then(|&ci| self.charset.get(ci as usize)) {
                        Some(c) => *c,
                        None => continue,
                    }
                } else {
                    match self.charset.get(r) {
                        Some(c) => *c,
                        None => continue,
                    }
                };
                if ch == '\0' {
                    continue;
                }
                let replace = best
                    .get(&ch)
                    .map(|old| score > old.score)
                    .unwrap_or(true);
                if replace {
                    best.insert(
                        ch,
                        Candidate {
                            char: ch.to_string(),
                            score: (score * 10000.0).round() / 10000.0,
                            group: g.name.clone(),
                        },
                    );
                }
            }
        }
        let mut cands: Vec<Candidate> = best.into_values().collect();
        cands.sort_by(|a, b| b.score.total_cmp(&a.score).then(a.char.cmp(&b.char)));
        cands.truncate(topk.max(1));
        if used_plugin {
            provider_used = self.accel.active_provider.clone();
        }
        Ok(Prediction {
            candidates: cands,
            provider_used,
            fallback_notes,
        })
    }

/// 灰/二值双特征加权原型打分（给前端后端加速模式用；返回去重后的 topK 候选）。
pub fn predict_feature_pair_candidates(
    &self,
    q_gray: Option<&[f32]>,
    q_bin: Option<&[f32]>,
    w_gray: f32,
    w_bin: f32,
    topk: usize,
    inner_parallel: bool,
) -> Result<Vec<Candidate>, String> {
    if q_gray.is_none() && q_bin.is_none() {
        return Err("缺少特征向量（gray/binary 至少一个）".to_string());
    }
    if let Some(q) = q_gray {
        if q.len() != self.dim {
            return Err(format!("gray 特征维度不匹配：{} != {}", q.len(), self.dim));
        }
    }
    if let Some(q) = q_bin {
        if q.len() != self.dim {
            return Err(format!("binary 特征维度不匹配：{} != {}", q.len(), self.dim));
        }
    }
    let wg = if q_gray.is_some() { w_gray } else { 0.0 };
    let wb = if q_bin.is_some() { w_bin } else { 0.0 };
    let denom = (wg + wb).max(1e-6);
    let wg = wg / denom;
    let wb = wb / denom;
    let wide = topk.max(40).min(128);
    let mut best: HashMap<char, Candidate> = HashMap::new();
    for g in &self.groups {
        if g.count == 0 { continue; }
        let dim = self.dim;
        let bytes = &self.data[g.bytes_start..g.bytes_start + g.count * dim];
        let eval = |i: usize| -> (f32, u32) {
            let base = i * dim;
            let row = &bytes[base..base + dim];
            let s = match (q_gray, q_bin) {
                (Some(qg), Some(qb)) => {
                    let (dg, db) = dot_pair_u8_f32(row, qg, qb);
                    dg * wg + db * wb
                }
                (Some(qg), None) => dot_u8_f32(row, qg) * wg,
                (None, Some(qb)) => dot_u8_f32(row, qb) * wb,
                _ => 0.0,
            };
            (s / g.norms[i], i as u32)
        };
        let mut pairs: Vec<(f32, u32)> = if inner_parallel {
            (0..g.count).into_par_iter().map(eval).collect()
        } else {
            (0..g.count).map(eval).collect()
        };
        let k = wide.min(pairs.len());
        if k < pairs.len() {
            pairs.select_nth_unstable_by(k - 1, |a, b| b.0.total_cmp(&a.0));
            pairs.truncate(k);
        }
        for (score, row) in pairs {
            let r = row as usize;
            let ch = if let Some(idxs) = &g.indices {
                match idxs.get(r).and_then(|&ci| self.charset.get(ci as usize)) {
                    Some(c) => *c,
                    None => continue,
                }
            } else {
                match self.charset.get(r) {
                    Some(c) => *c,
                    None => continue,
                }
            };
            if ch == '\0' { continue; }
            let replace = best.get(&ch).map(|old| score > old.score).unwrap_or(true);
            if replace {
                best.insert(ch, Candidate {
                    char: ch.to_string(),
                    score: (score * 10000.0).round() / 10000.0,
                    group: g.name.clone(),
                });
            }
        }
    }
    let mut cands: Vec<Candidate> = best.into_values().collect();
    cands.sort_by(|a, b| b.score.total_cmp(&a.score).then(a.char.cmp(&b.char)));
    cands.truncate(topk.max(1));
    Ok(cands)
}
}

fn decode_norms(pack: &[u8], start: usize, count: usize) -> Result<Vec<f32>, String> {
    let mut norms = Vec::with_capacity(count);
    for i in 0..count {
        let p = start + i * 4;
        if p + 4 > pack.len() {
            return Err("范数数据越界".to_string());
        }
        let mut v = f32::from_le_bytes(pack[p..p + 4].try_into().unwrap());
        if !v.is_finite() || v <= 0.0 {
            v = 1.0;
        }
        norms.push(v);
    }
    Ok(norms)
}

/// 同时计算一行原型与 gray/binary 两个查询向量的点积：行字节只读一遍（后端双特征加速核心热路径）。
#[inline]
fn dot_pair_u8_f32(row: &[u8], qg: &[f32], qb: &[f32]) -> (f32, f32) {
    let n = row.len().min(qg.len()).min(qb.len());
    let mut g0 = 0f32; let mut g1 = 0f32; let mut g2 = 0f32; let mut g3 = 0f32;
    let mut b0 = 0f32; let mut b1 = 0f32; let mut b2 = 0f32; let mut b3 = 0f32;
    let mut j = 0usize;
    while j + 4 <= n {
        let r0 = row[j] as f32; let r1 = row[j + 1] as f32; let r2 = row[j + 2] as f32; let r3 = row[j + 3] as f32;
        g0 += r0 * qg[j]; g1 += r1 * qg[j + 1]; g2 += r2 * qg[j + 2]; g3 += r3 * qg[j + 3];
        b0 += r0 * qb[j]; b1 += r1 * qb[j + 1]; b2 += r2 * qb[j + 2]; b3 += r3 * qb[j + 3];
        j += 4;
    }
    let mut sg = (g0 + g1) + (g2 + g3);
    let mut sb = (b0 + b1) + (b2 + b3);
    while j < n {
        let r = row[j] as f32;
        sg += r * qg[j]; sb += r * qb[j];
        j += 1;
    }
    (sg, sb)
}

#[inline]
fn dot_u8_f32(row: &[u8], q: &[f32]) -> f32 {
    // 4 路独立累加便于 LLVM 自动向量化（u8→f32 + FMA），最后合并；尾部按标量补齐。
    let n = row.len().min(q.len());
    let mut a0 = 0f32;
    let mut a1 = 0f32;
    let mut a2 = 0f32;
    let mut a3 = 0f32;
    let mut j = 0usize;
    while j + 4 <= n {
        a0 += (row[j] as f32) * q[j];
        a1 += (row[j + 1] as f32) * q[j + 1];
        a2 += (row[j + 2] as f32) * q[j + 2];
        a3 += (row[j + 3] as f32) * q[j + 3];
        j += 4;
    }
    let mut s = (a0 + a1) + (a2 + a3);
    while j < n {
        s += (row[j] as f32) * q[j];
        j += 1;
    }
    s
}

fn score_group_cpu(engine: &ModelEngine, g: &Group, q: &[f32], wide: usize, inner_parallel: bool) -> Vec<(f32, u32)> {
    if g.count == 0 {
        return Vec::new();
    }
    let dim = engine.dim;
    let bytes = &engine.data[g.bytes_start..g.bytes_start + g.count * dim];
    let eval = |i: usize| -> (f32, u32) {
        let base = i * dim;
        let row = &bytes[base..base + dim];
        (dot_u8_f32(row, q) / g.norms[i], i as u32)
    };
    let mut pairs: Vec<(f32, u32)> = if inner_parallel {
        (0..g.count).into_par_iter().map(eval).collect()
    } else {
        (0..g.count).map(eval).collect()
    };
    let k = wide.min(pairs.len());
    if k < pairs.len() {
        pairs.select_nth_unstable_by(k - 1, |a, b| b.0.total_cmp(&a.0));
        pairs.truncate(k);
    }
    pairs.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    pairs
}

/// 显式向量余弦评分（给 /api/native_accel/score 用，vectors 为 f32 平铺）。
pub fn cosine_topk_f32(query: &[f32], vectors: &[Vec<f32>], topk: usize) -> Result<Vec<(usize, f32)>, String> {
    let dim = query.len();
    if dim == 0 {
        return Err("query 为空".to_string());
    }
    let qnorm: f32 = query.iter().map(|x| x * x).sum::<f32>().sqrt();
    if qnorm <= 0.0 {
        return Err("query 范数为 0".to_string());
    }
    let mut scored: Vec<(usize, f32)> = vectors
        .par_iter()
        .enumerate()
        .map(|(i, v)| {
            if v.len() != dim {
                return Err(format!("vectors[{i}] 维度 {} != query 维度 {dim}", v.len()));
            }
            let mut dot = 0f32;
            let mut n2 = 0f32;
            for j in 0..dim {
                dot += query[j] * v[j];
                n2 += v[j] * v[j];
            }
            let norm = n2.sqrt();
            let sc = if norm > 0.0 { dot / (qnorm * norm) } else { 0.0 };
            Ok((i, sc))
        })
        .collect::<Result<Vec<_>, String>>()?;
    scored.sort_by(|a, b| b.1.total_cmp(&a.1).then(a.0.cmp(&b.0)));
    scored.truncate(topk.max(1));
    Ok(scored)
}
