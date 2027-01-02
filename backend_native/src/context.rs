//! 整行/整块上下文编码引擎（Rust 原生等价实现，读取 model/line_block_context.json）。
//!
//! 与前端 web/line_block_context.js 对齐：整块按行编码为 token 序列、delta-varint + base64 bigram 解码、
//! 影子分析 analyze 与候选内保守重排 rescore / rescoreSequence；不查表、不引入候选表外字。
use base64::Engine as _;
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, HashMap};
use std::fs;
use std::path::Path;

#[derive(Clone)]
pub struct ContextEngine {
    pub charset: Vec<char>,
    ci: HashMap<char, usize>,
    uni: HashMap<char, u64>,
    by_prev: HashMap<char, HashMap<char, u64>>,
    pub total_bigrams: usize,
    pub bigram_count: usize,
    pub bigrams_bytes: usize,
    pub line_count: usize,
    pub block_count: usize,
    pub name: String,
    pub path: String,
}

fn is_han(ch: char) -> bool {
    let o = ch as u32;
    (0x4e00..=0x9fff).contains(&o) || (0x3400..=0x4dbf).contains(&o)
}

fn read_varint(bytes: &[u8], p: &mut usize) -> Result<u64, String> {
    let mut x: u64 = 0;
    let mut shift: u32 = 0;
    while *p < bytes.len() {
        let b = bytes[*p];
        *p += 1;
        x |= ((b & 0x7f) as u64) << shift;
        if b & 0x80 == 0 {
            return Ok(x);
        }
        shift += 7;
        if shift > 63 {
            return Err("varint overflow".to_string());
        }
    }
    Err("varint truncated".to_string())
}

fn write_varint(out: &mut Vec<u8>, mut n: u64) {
    loop {
        let b = (n & 0x7f) as u8;
        n >>= 7;
        if n != 0 {
            out.push(b | 0x80);
        } else {
            out.push(b);
            break;
        }
    }
}

fn write_signed(out: &mut Vec<u8>, n: i64) {
    let z = if n >= 0 { (n as u64) * 2 } else { ((-n) as u64) * 2 - 1 };
    write_varint(out, z);
}

fn read_signed(bytes: &[u8], p: &mut usize) -> Result<i64, String> {
    let z = read_varint(bytes, p)?;
    Ok(if z % 2 == 0 { (z / 2) as i64 } else { -(((z + 1) / 2) as i64) })
}

impl ContextEngine {
    pub fn load(path: &Path) -> Result<Self, String> {
        let raw = fs::read_to_string(path).map_err(|e| format!("读取上下文模型失败 {}：{e}", path.display()))?;
        let m: Value = serde_json::from_str(&raw).map_err(|e| format!("解析上下文模型失败：{e}"))?;
        if m.get("format").and_then(|v| v.as_str()) != Some("snow-line-block-context") {
            return Err("上下文模型 format 不是 snow-line-block-context".to_string());
        }
        let cs = m.get("charset").and_then(|v| v.as_str()).unwrap_or("");
        let charset: Vec<char> = cs.chars().collect();
        let counts: Vec<u64> = m
            .get("counts")
            .and_then(|v| v.as_array())
            .map(|a| a.iter().map(|x| x.as_u64().unwrap_or(0)).collect())
            .unwrap_or_default();
        let mut ci = HashMap::new();
        let mut uni = HashMap::new();
        for (i, ch) in charset.iter().enumerate() {
            ci.insert(*ch, i);
            uni.insert(*ch, counts.get(i).copied().unwrap_or(0));
        }
        let b64 = m.get("bigrams_b64").and_then(|v| v.as_str()).unwrap_or("");
        let bytes = base64::engine::general_purpose::STANDARD
            .decode(b64)
            .map_err(|e| format!("bigram base64 解码失败：{e}"))?;
        let n = charset.len().max(1);
        let mut by_prev: HashMap<char, HashMap<char, u64>> = HashMap::new();
        let mut p = 0usize;
        let mut prev_key: u64 = 0;
        let mut total = 0usize;
        while p < bytes.len() {
            let delta = read_varint(&bytes, &mut p)?;
            let cnt = read_varint(&bytes, &mut p)?;
            let key = prev_key.saturating_add(delta);
            prev_key = key;
            let a = (key as usize) / n;
            let b = (key as usize) % n;
            if let (Some(ac), Some(bc)) = (charset.get(a), charset.get(b)) {
                by_prev.entry(*ac).or_default().insert(*bc, cnt);
            }
            total += 1;
        }
        Ok(Self {
            charset,
            ci,
            uni,
            by_prev,
            total_bigrams: total,
            bigram_count: m.get("bigram_count").and_then(|v| v.as_u64()).unwrap_or(total as u64) as usize,
            bigrams_bytes: m.get("bigrams_bytes").and_then(|v| v.as_u64()).unwrap_or(bytes.len() as u64) as usize,
            line_count: m.get("line_count").and_then(|v| v.as_u64()).unwrap_or(0) as usize,
            block_count: m.get("block_count").and_then(|v| v.as_u64()).unwrap_or(0) as usize,
            name: m.get("name").and_then(|v| v.as_str()).unwrap_or("离线整行/整块上下文编码模型").to_string(),
            path: path.to_string_lossy().to_string(),
        })
    }

    pub fn health_json(&self) -> Value {
        json!({
            "ok": true,
            "available": true,
            "format": "snow-line-block-context",
            "name": self.name,
            "path": self.path,
            "charset": self.charset.len(),
            "charset_size": self.charset.len(),
            "bigram_count": self.bigram_count,
            "decoded_bigram_count": self.total_bigrams,
            "bigrams_bytes": self.bigrams_bytes,
            "line_count": self.line_count,
            "block_count": self.block_count,
            "engine": "native-rust-context-v1",
        })
    }

    fn han_index(&self, ch: char) -> i64 {
        self.ci.get(&ch).map(|i| *i as i64).unwrap_or(-1)
    }

    fn encode_char(&self, ch: char) -> i64 {
        let i = self.han_index(ch);
        if i >= 0 { i } else { -((ch as i64) + 1) }
    }

    fn decode_token(&self, t: i64) -> String {
        if t >= 0 {
            self.charset.get(t as usize).map(|c| c.to_string()).unwrap_or_default()
        } else {
            let o = (-t - 1) as u32;
            char::from_u32(o).map(|c| c.to_string()).unwrap_or_default()
        }
    }

    fn encode_line(&self, text: &str) -> Vec<i64> {
        text.chars().map(|c| self.encode_char(c)).collect()
    }

    fn decode_line(&self, tokens: &[i64]) -> String {
        tokens.iter().map(|t| self.decode_token(*t)).collect()
    }

    pub fn encode_block_value(&self, text: &str) -> Value {
        let norm = text.replace("\r\n", "\n").replace('\r', "\n");
        let lines: Vec<Vec<i64>> = norm.split('\n').map(|l| self.encode_line(l)).collect();
        let token_count: usize = lines.iter().map(|l| l.len()).sum();
        json!({
            "format": "snow-line-block-encoding",
            "version": "1.0",
            "lines": lines,
            "lineCount": lines.len(),
            "tokenCount": token_count,
        })
    }

    pub fn decode_block_value(&self, enc: &Value) -> Result<String, String> {
        let lines = enc.get("lines").and_then(|v| v.as_array()).ok_or("缺少 lines")?;
        let mut out: Vec<String> = Vec::with_capacity(lines.len());
        for line in lines {
            let arr = line.as_array().ok_or("lines 元素必须是数组")?;
            let mut toks = Vec::with_capacity(arr.len());
            for x in arr {
                toks.push(x.as_i64().ok_or("token 必须是整数")?);
            }
            out.push(self.decode_line(&toks));
        }
        Ok(out.join("\n"))
    }

    pub fn serialize_block_value(&self, enc: &Value) -> Result<String, String> {
        let lines = enc.get("lines").and_then(|v| v.as_array()).ok_or("缺少 lines")?;
        let mut buf: Vec<u8> = Vec::new();
        write_varint(&mut buf, lines.len() as u64);
        for line in lines {
            let arr = line.as_array().ok_or("lines 元素必须是数组")?;
            write_varint(&mut buf, arr.len() as u64);
            for x in arr {
                write_signed(&mut buf, x.as_i64().ok_or("token 必须是整数")?);
            }
        }
        Ok(base64::engine::general_purpose::STANDARD.encode(&buf))
    }

    pub fn deserialize_block_value(&self, b64: &str) -> Result<Value, String> {
        let bytes = base64::engine::general_purpose::STANDARD
            .decode(b64.trim())
            .map_err(|e| format!("base64 解码失败：{e}"))?;
        let mut p = 0usize;
        let lc = read_varint(&bytes, &mut p)? as usize;
        let mut lines: Vec<Vec<i64>> = Vec::with_capacity(lc);
        let mut token_count = 0usize;
        for _ in 0..lc {
            let n = read_varint(&bytes, &mut p)? as usize;
            let mut line = Vec::with_capacity(n);
            for _ in 0..n {
                line.push(read_signed(&bytes, &mut p)?);
            }
            token_count += line.len();
            lines.push(line);
        }
        if p != bytes.len() {
            return Err("trailing bytes".to_string());
        }
        Ok(json!({
            "format": "snow-line-block-encoding",
            "version": "1.0",
            "lines": lines,
            "lineCount": lc,
            "tokenCount": token_count,
        }))
    }

    pub fn bigram_count(&self, a: char, b: char) -> u64 {
        if !is_han(a) || !is_han(b) {
            return 0;
        }
        self.by_prev.get(&a).and_then(|m| m.get(&b)).copied().unwrap_or(0)
    }

    pub fn unigram_count(&self, a: char) -> u64 {
        self.uni.get(&a).copied().unwrap_or(0)
    }

    fn log_prob(&self, prev: char, cur: char) -> f64 {
        let n = self.charset.len().max(1) as f64;
        let num = self.bigram_count(prev, cur) as f64 + 0.5;
        let den = self.unigram_count(prev) as f64 + 0.5 * n;
        (num / den).ln()
    }

    fn score_char(&self, prev: Option<char>, cur: char, next: Option<char>) -> (f64, i64, u64) {
        let mut s = 0f64;
        let mut used = 0i64;
        if let Some(p) = prev {
            if is_han(p) {
                s += self.log_prob(p, cur);
                used += 1;
            }
        }
        if let Some(nx) = next {
            if is_han(nx) {
                s += self.log_prob(cur, nx);
                used += 1;
            }
        }
        let support = prev.map(|p| self.bigram_count(p, cur)).unwrap_or(0)
            + next.map(|nx| self.bigram_count(cur, nx)).unwrap_or(0);
        ((if used > 0 { s / used as f64 } else { -20.0 }), used, support)
    }

    fn neighbors(ctx: Option<&Value>, body: &Value) -> (Option<char>, Option<char>) {
        let ctx = ctx.or_else(|| body.get("ctx")).or_else(|| body.get("context"));
        let last_char = |s: &str| s.chars().last();
        let first_char = |s: &str| s.chars().next();
        if let Some(c) = ctx {
            if let Some(s) = c.as_str() {
                return (last_char(s), None);
            }
            if let Some(o) = c.as_object() {
                if o.contains_key("prevText") || o.contains_key("nextText") {
                    let p = o.get("prevText").and_then(|v| v.as_str()).unwrap_or("");
                    let n = o.get("nextText").and_then(|v| v.as_str()).unwrap_or("");
                    let prev = last_char(p).or_else(|| o.get("prev").and_then(|v| v.as_str()).and_then(last_char));
                    let next = first_char(n).or_else(|| o.get("next").and_then(|v| v.as_str()).and_then(first_char));
                    return (prev, next);
                }
                if o.contains_key("prev") || o.contains_key("next") {
                    let prev = o.get("prev").and_then(|v| v.as_str()).and_then(last_char);
                    let next = o.get("next").and_then(|v| v.as_str()).and_then(first_char);
                    return (prev, next);
                }
            }
        }
        let prev = body.get("prevText").and_then(|v| v.as_str()).and_then(last_char);
        let next = body.get("nextText").and_then(|v| v.as_str()).and_then(first_char);
        (prev, next)
    }

    fn opt_f64(opts: Option<&Value>, key: &str, default: f64) -> f64 {
        opts.and_then(|o| o.get(key)).and_then(|v| v.as_f64()).unwrap_or(default)
    }

    pub fn analyze_value(&self, gm: &Value, ctx: Option<&Value>, opts: Option<&Value>) -> Value {
        let min_support = Self::opt_f64(opts, "minSupport", 1.0);
        let min_delta = Self::opt_f64(opts, "minDelta", 0.35);
        let score_gap_max = Self::opt_f64(opts, "scoreGapMax", 0.08);
        let trust_top1_min = Self::opt_f64(opts, "trustTop1Min", 0.995);
        let from_char = gm.get("char").and_then(|v| v.as_str()).unwrap_or("");
        let mut out = json!({"applied": false, "reason": "", "from": from_char, "to": from_char, "delta": 0.0});
        let cands = match gm.get("candidates").and_then(|v| v.as_array()) {
            Some(c) if c.len() >= 2 => c,
            _ => { out["reason"] = json!("no-candidates"); return out; }
        };
        if from_char.chars().count() != 1 { out["reason"] = json!("no-candidates"); return out; }
        let (prev, next) = Self::neighbors(ctx, &json!({}));
        // neighbors 使用传入 ctx；兼容 body 顶层字段已在调用方合并进 ctx
        if prev.is_none() && next.is_none() { out["reason"] = json!("no-context"); return out; }
        if gm.get("hdStrong").and_then(|v| v.as_bool()).unwrap_or(false) {
            out["reason"] = json!("hd-strong"); return out;
        }
        let c0_char = from_char.chars().next().unwrap();
        let c0_score = gm.get("score").and_then(|v| v.as_f64())
            .or_else(|| cands.first().and_then(|c| c.get("score")).and_then(|v| v.as_f64()))
            .unwrap_or(0.0);
        if !is_han(c0_char) { out["reason"] = json!("non-han-top"); return out; }
        if c0_score >= trust_top1_min { out["reason"] = json!("trust-top1"); return out; }
        let top_cand_score = cands.first().and_then(|c| c.get("score")).and_then(|v| v.as_f64()).unwrap_or(0.0);
        if c0_score - top_cand_score > score_gap_max { out["reason"] = json!("gap-too-wide"); return out; }
        let (top_score, _used, top_support) = self.score_char(prev, c0_char, next);
        let mut best_char: Option<char> = None;
        let mut best_score = -1e18f64;
        let mut best_support = 0u64;
        for c in cands {
            let chs = c.get("char").and_then(|v| v.as_str()).unwrap_or("");
            if chs.chars().count() != 1 { continue; }
            let ch = chs.chars().next().unwrap();
            if ch == c0_char || !is_han(ch) { continue; }
            let sc = c.get("score").and_then(|v| v.as_f64()).unwrap_or(0.0);
            if c0_score - sc > score_gap_max { continue; }
            let (cs, _, support) = self.score_char(prev, ch, next);
            if (support as f64) < min_support { continue; }
            if cs > best_score { best_score = cs; best_char = Some(ch); best_support = support; }
        }
        let best = match best_char {
            Some(b) => b,
            None => { out["reason"] = json!("no-supported-alt"); return out; }
        };
        let delta = best_score - top_score;
        out["delta"] = json!(delta);
        out["from"] = json!(c0_char.to_string());
        out["to"] = json!(best.to_string());
        if delta < min_delta { out["reason"] = json!("delta-below-threshold"); return out; }
        if top_support == 0 && best_score <= -19.0 { out["reason"] = json!("sparse"); return out; }
        let _ = best_support;
        out["applied"] = json!(true);
        out["reason"] = json!("bigram");
        out["score"] = json!(top_score);
        out["altScore"] = json!(best_score);
        out
    }

    pub fn analyze_with_body(&self, gm: &Value, ctx: Option<&Value>, opts: Option<&Value>, body: &Value) -> Value {
        let (prev, next) = Self::neighbors(ctx, body);
        if prev.is_none() && next.is_none() {
            let mut out = json!({"applied": false, "reason": "no-context", "from": gm.get("char").and_then(|v| v.as_str()).unwrap_or(""), "to": gm.get("char").and_then(|v| v.as_str()).unwrap_or(""), "delta": 0.0});
            if gm.get("candidates").and_then(|v| v.as_array()).map(|a| a.len() < 2).unwrap_or(true) {
                out["reason"] = json!("no-candidates");
            }
            if gm.get("hdStrong").and_then(|v| v.as_bool()).unwrap_or(false) { out["reason"] = json!("hd-strong"); }
            return out;
        }
        let mut ctx_obj = json!({});
        if let Some(p) = prev { ctx_obj["prev"] = json!(p.to_string()); }
        if let Some(n) = next { ctx_obj["next"] = json!(n.to_string()); }
        self.analyze_value(gm, Some(&ctx_obj), opts)
    }

    pub fn rescore_value(&self, gm: &Value, ctx: Option<&Value>, opts: Option<&Value>, body: &Value) -> Value {
        let enabled = opts.and_then(|o| o.get("enabled")).and_then(|v| v.as_bool()).unwrap_or(false);
        if !enabled { return gm.clone(); }
        let a = self.analyze_with_body(gm, ctx, opts, body);
        if a.get("applied").and_then(|v| v.as_bool()) != Some(true) { return gm.clone(); }
        let to = a.get("to").and_then(|v| v.as_str()).unwrap_or("");
        let cands = gm.get("candidates").and_then(|v| v.as_array()).cloned().unwrap_or_default();
        let mut alt: Option<Value> = None;
        for c in &cands {
            if c.get("char").and_then(|v| v.as_str()) == Some(to) { alt = Some(c.clone()); break; }
        }
        let alt_cand = match alt { Some(c) => c, None => return gm.clone() };
        let old_score = gm.get("score").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let alt_score = alt_cand.get("score").and_then(|v| v.as_f64()).unwrap_or(0.0);
        let mut rest: Vec<Value> = cands.iter().filter(|c| c.get("char").and_then(|v| v.as_str()) != Some(to)).cloned().collect();
        rest.insert(0, alt_cand);
        let mut res = gm.clone();
        if let Some(o) = res.as_object_mut() {
            o.insert("char".to_string(), json!(to));
            o.insert("score".to_string(), json!(old_score.max(alt_score)));
            o.insert("candidates".to_string(), json!(rest));
            o.insert("lineBlockContextApplied".to_string(), json!(true));
            o.insert("lineBlockContextDelta".to_string(), a.get("delta").cloned().unwrap_or(json!(0.0)));
            o.insert("lineBlockContextFrom".to_string(), a.get("from").cloned().unwrap_or(json!("")));
        }
        res
    }

    pub fn rescore_sequence_value(&self, items: &Value, opts: Option<&Value>, body: &Value) -> Value {
        let arr = items.as_array().cloned().unwrap_or_default();
        let enabled = opts.and_then(|o| o.get("enabled")).and_then(|v| v.as_bool()).unwrap_or(false);
        let mut out_items: Vec<Value> = arr.iter().map(|it| {
            let mut o = it.as_object().cloned().unwrap_or_else(Map::new);
            if let Some(gm) = o.get("gm").cloned() {
                let mut gmo = gm.as_object().cloned().unwrap_or_else(Map::new);
                if let Some(cs) = gmo.get("candidates").and_then(|v| v.as_array()).cloned() {
                    gmo.insert("candidates".to_string(), json!(cs));
                }
                o.insert("gm".to_string(), Value::Object(gmo));
            }
            Value::Object(o)
        }).collect();
        if out_items.is_empty() {
            return json!({"ok": true, "items": out_items, "applied": 0, "shadow": 0, "changes": [], "enabled": enabled});
        }
        let mut groups: BTreeMap<i64, Vec<usize>> = BTreeMap::new();
        for (i, it) in out_items.iter().enumerate() {
            let ln = it.get("line").and_then(|v| v.as_i64()).unwrap_or(0);
            groups.entry(ln).or_default().push(i);
        }
        let mut changes: Vec<Value> = Vec::new();
        let mut applied_count = 0usize;
        let mut shadow_count = 0usize;
        let passes = if enabled { 2 } else { 1 };
        for pass in 0..passes {
            for (line, idxs) in groups.iter() {
                let mut chars: Vec<String> = idxs.iter().map(|&i| {
                    out_items[i].get("gm").and_then(|g| g.get("char")).and_then(|v| v.as_str()).unwrap_or("").to_string()
                }).collect();
                for p in 0..idxs.len() {
                    let i = idxs[p];
                    let locked = out_items[i].get("locked").and_then(|v| v.as_bool()).unwrap_or(false);
                    if locked { continue; }
                    let gm = match out_items[i].get("gm") { Some(g) if g.is_object() => g.clone(), _ => continue };
                    let prev_text: String = chars[..p].iter().rev().take(8).cloned().collect::<Vec<_>>().into_iter().rev().collect();
                    let next_text: String = chars[p + 1..].iter().take(8).cloned().collect::<Vec<_>>().join("");
                    if prev_text.is_empty() && next_text.is_empty() { continue; }
                    let mut ctx = json!({});
                    if !prev_text.is_empty() { ctx["prevText"] = json!(prev_text); }
                    if !next_text.is_empty() { ctx["nextText"] = json!(next_text); }
                    let diag = self.analyze_with_body(&gm, Some(&ctx), opts, body);
                    if diag.get("applied").and_then(|v| v.as_bool()) != Some(true) { continue; }
                    changes.push(json!({
                        "line": line, "pos": p,
                        "from": diag.get("from").cloned().unwrap_or(json!("")),
                        "to": diag.get("to").cloned().unwrap_or(json!("")),
                        "delta": diag.get("delta").cloned().unwrap_or(json!(0.0)),
                        "pass": pass,
                    }));
                    if enabled {
                        let mut opts2 = opts.cloned().unwrap_or(json!({}));
                        if let Some(o) = opts2.as_object_mut() { o.insert("enabled".to_string(), json!(true)); }
                        let next_gm = self.rescore_value(&gm, Some(&ctx), Some(&opts2), body);
                        let old_ch = gm.get("char").and_then(|v| v.as_str()).unwrap_or("").to_string();
                        let new_ch = next_gm.get("char").and_then(|v| v.as_str()).unwrap_or("").to_string();
                        if next_gm != gm && new_ch != old_ch {
                            if let Some(o) = out_items[i].as_object_mut() {
                                o.insert("gm".to_string(), next_gm);
                            }
                            chars[p] = new_ch;
                            applied_count += 1;
                        }
                    } else {
                        shadow_count += 1;
                    }
                }
            }
        }
        json!({
            "ok": true,
            "items": out_items,
            "applied": applied_count,
            "shadow": shadow_count,
            "changes": changes,
            "enabled": enabled,
        })
    }
}
