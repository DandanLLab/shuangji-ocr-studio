//! 霜迹 OCR 工坊 · 纯原生后端通用库（Rust）
//!
//! 可作为：
//! 1) 独立 HTTP 服务（直接运行 `shuangji-backend-native`）；
//! 2) 可链接的 Rust 库（`NativeService`、`native_router` 可直接挂载/合并到其他 Axum 路由）；
//! 3) 面向现有 Python / Node / C 后端的原生动态库（`ffi` 模块导出 C ABI，`shuangji_native_call`
//!    统一分发全部原生路由，现有后端只需把路由转发过来即可复用原生识别/加速能力，无需重写业务）。

pub mod accel;
pub mod context;
pub mod feature;
pub mod ffi;
pub mod model;

use accel::{init_accel, RequestedProvider};
use axum::extract::{DefaultBodyLimit, Request, State};
use axum::http::{StatusCode};
use axum::middleware::{self, Next};
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use base64::Engine as _;
use feature::{extract_feature_from_rgb, DEFAULT_FEATURE_N};
use image::RgbImage;
use model::{cosine_topk_f32, ModelEngine};
use rayon::prelude::*;
use serde::Deserialize;
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::sync::Arc;
use std::time::{Instant, SystemTime, UNIX_EPOCH};
use tower_http::cors::{Any, CorsLayer};

/// 原生后端服务对象：持有模型引擎、根目录、鉴权配置与启动时间。
/// 既有 Rust 后端可直接把它作为状态传入 `native_router`，也可直接调用下面的 JSON 方法。
pub struct NativeService {
    pub root: PathBuf,
    pub engine: Arc<ModelEngine>,
    pub context: Option<context::ContextEngine>,
    pub api_key: Option<String>,
    pub started_at: Instant,
    pub load_ms: f64,
}

pub struct PredictComputed {
    pub prediction: model::Prediction,
    pub feature_ms: f64,
    pub score_ms: f64,
    pub top_score: f32,
    pub text: String,
}

impl NativeService {
    pub fn load(
        root: PathBuf,
        model: PathBuf,
        provider: RequestedProvider,
        plugin: Option<&str>,
        api_key: Option<String>,
    ) -> Result<Self, String> {
        let accel = Arc::new(init_accel(&root, provider, plugin));
        let t0 = Instant::now();
        let engine = ModelEngine::load(&model, accel)?;
        let load_ms = t0.elapsed().as_secs_f64() * 1000.0;
        let mut svc = Self::from_engine(root, Arc::new(engine), api_key, load_ms);
        let ctx_path = svc.root.join("model").join("line_block_context.json");
        if ctx_path.is_file() {
            svc.context = context::ContextEngine::load(&ctx_path).ok();
        }
        Ok(svc)
    }

    pub fn from_engine(
        root: PathBuf,
        engine: Arc<ModelEngine>,
        api_key: Option<String>,
        load_ms: f64,
    ) -> Self {
        let context = {
            let ctx_path = root.join("model").join("line_block_context.json");
            if ctx_path.is_file() { context::ContextEngine::load(&ctx_path).ok() } else { None }
        };
        Self {
            root,
            engine,
            context,
            api_key,
            started_at: Instant::now(),
            load_ms,
        }
    }

    pub fn caps_value(&self) -> Value {
        let a = &self.engine.accel;
        json!({
            "cpu": a.caps.cpu,
            "gpu": a.caps.gpu,
            "npu": a.caps.npu,
            "active_provider": a.active_provider,
            "requested_provider": a.caps.requested_provider,
            "plugin": a.caps.plugin,
            "plugin_load_errors": a.caps.plugin_load_errors,
            "selection_note": a.caps.selection_note,
        })
    }

    pub fn health_json(&self) -> Value {
        json!({
            "ok": true,
            "service": "shuangji-backend-native",
            "native": true,
            "runtime": "rust",
            "version": env!("CARGO_PKG_VERSION"),
            "root": self.root,
            "models_files": count_model_files(&self.root),
            "datasets": count_dataset_dirs(&self.root),
            "teachers": 0,
            "prefer_teacher_by_default": false,
            "trajectory_engine": false,
            "engine": "native-rust-sjrp-v1",
            "model_loaded": true,
            "model": {
                "name": self.engine.name,
                "charset_size": self.engine.charset.len(),
                "dim": self.engine.dim,
                "feature": [self.engine.fw, self.engine.fh],
                "groups": self.engine.group_count(),
                "extras": self.engine.extras.len(),
                "pack_bytes": self.engine.model_bytes(),
                "model_load_ms": self.load_ms,
            },
            "device_caps": self.caps_value(),
            "context": self.context.as_ref().map(|c| c.health_json()).unwrap_or(json!({"available": false})),
            "uptime_ms": self.started_at.elapsed().as_millis() as u64,
            "time": now_string(),
        })
    }

    pub fn state_json(&self) -> Value {
        let ds_names: Vec<String> = std::fs::read_dir(self.root.join("dataset"))
            .map(|rd| {
                let mut v: Vec<String> = rd
                    .flatten()
                    .filter(|e| e.path().is_dir())
                    .map(|e| e.file_name().to_string_lossy().to_string())
                    .collect();
                v.sort();
                v
            })
            .unwrap_or_default();
        json!({
            "ok": true,
            "service": "shuangji-backend-native",
            "runtime": "rust",
            "root": self.root,
            "big_model": {
                "name": self.engine.name,
                "charset_size": self.engine.charset.len(),
                "extras": self.engine.extras,
            },
            "loaded_models": ["big_model.json"],
            "loaded_count": 1,
            "errors": [],
            "recognition": {},
            "datasets": ds_names.len(),
            "dataset_names": ds_names,
            "teachers": 0,
            "context": self.context.as_ref().map(|c| c.health_json()).unwrap_or(json!({"available": false})),
            "device_caps": self.caps_value(),
            "time": now_string(),
        })
    }

    pub fn load_models_json(&self) -> Value {
        json!({
            "ok": true,
            "loaded": [{
                "file": "big_model.json",
                "native_pack": self.engine.model_path,
                "charset_size": self.engine.charset.len(),
                "dim": self.engine.dim,
                "groups": self.engine.group_count(),
                "engine": "native-rust-sjrp-v1",
                "provider": self.engine.accel.active_provider,
            }],
            "count": 1,
            "errors": [],
        })
    }

    pub fn providers_json(&self) -> Value {
        json!({
            "ok": true,
            "active_provider": self.engine.accel.active_provider,
            "providers": ["cpu-rust", "gpu:plugin-abi", "npu:plugin-abi"],
            "capability": self.caps_value(),
            "protocol": "shuangji-native-accel-v1",
        })
    }

    pub fn native_accel_status_json(&self) -> Value {
        let a = &self.engine.accel;
        json!({
            "ok": true,
            "service": "shuangji-backend-native",
            "runtime": "rust",
            "platform": std::env::consts::OS,
            "arch": std::env::consts::ARCH,
            "cpu_cores": a.caps.cpu.cores,
            "active_provider": a.active_provider,
            "requested_provider": a.caps.requested_provider,
            "cpu": a.caps.cpu,
            "gpu": a.caps.gpu,
            "npu": a.caps.npu,
            "plugin": a.caps.plugin,
            "plugin_load_errors": a.caps.plugin_load_errors,
            "selection_note": a.caps.selection_note,
            "model_loaded": true,
            "model": {
                "name": self.engine.name,
                "charset_size": self.engine.charset.len(),
                "dim": self.engine.dim,
                "groups": self.engine.group_count(),
                "extras": self.engine.extras.len(),
            },
        })
    }

    pub fn score_json(&self, body: &Value) -> Result<Value, String> {
        let query = json_f32_vec(body.get("query").ok_or("缺少 query")?)?;
        let vectors_val = body.get("vectors").ok_or("缺少 vectors（显式向量模式）")?;
        let vectors_arr = vectors_val.as_array().ok_or("vectors 必须是二维数组")?;
        let mut vectors = Vec::with_capacity(vectors_arr.len());
        for v in vectors_arr {
            vectors.push(json_f32_vec(v)?);
        }
        let topk = body
            .get("topK")
            .or_else(|| body.get("topk"))
            .and_then(|v| v.as_u64())
            .map(|v| v as usize)
            .unwrap_or(8)
            .clamp(1, 256);
        let top = cosine_topk_f32(&query, &vectors, topk)?;
        let top: Vec<Value> = top
            .into_iter()
            .map(|(index, score)| json!({"index": index, "score": score}))
            .collect();
        Ok(json!({
            "ok": true,
            "provider": "cpu-rust",
            "protocol": "shuangji-native-accel-v1",
            "top": top,
        }))
    }

    pub fn predict_computed(&self, b64: &str, topk: usize) -> Result<PredictComputed, String> {
        self.predict_computed_with_parallel(b64, topk, true)
    }

    pub fn predict_computed_with_parallel(&self, b64: &str, topk: usize, inner_parallel: bool) -> Result<PredictComputed, String> {
        let t0 = Instant::now();
        let rgb = decode_image_b64(b64)?;
        let f = extract_feature_from_rgb(&rgb, DEFAULT_FEATURE_N)
            .ok_or_else(|| "未检测到内部码点（空白图）".to_string())?;
        let feature_ms = t0.elapsed().as_secs_f64() * 1000.0;
        let t1 = Instant::now();
        let prediction = self.engine.predict_feature_parallel(&f, topk, inner_parallel)?;
        let score_ms = t1.elapsed().as_secs_f64() * 1000.0;
        let top_score = prediction.candidates.first().map(|c| c.score).unwrap_or(0.0);
        let text = prediction
            .candidates
            .first()
            .map(|c| c.char.clone())
            .unwrap_or_default();
        Ok(PredictComputed {
            prediction,
            feature_ms,
            score_ms,
            top_score,
            text,
        })
    }

    pub fn model_file_predict_json(&self, b64: &str, topk: usize) -> Result<Value, String> {
        let t0 = Instant::now();
        let p = self.predict_computed(b64, topk.clamp(1, 100))?;
        let cands: Vec<Value> = p
            .prediction
            .candidates
            .iter()
            .map(|c| json!({"char": c.char, "score": c.score, "group": c.group}))
            .collect();
        Ok(json!({
            "ok": true,
            "text": p.text,
            "primary": p.text,
            "candidates": cands,
            "feature_dim": self.engine.dim,
            "model_groups": self.engine.group_count(),
            "engine": "native-rust-sjrp-v1",
            "provider": p.prediction.provider_used,
            "feature_ms": p.feature_ms,
            "score_ms": p.score_ms,
            "elapsed_ms": t0.elapsed().as_secs_f64() * 1000.0,
            "fallback_notes": p.prediction.fallback_notes,
            "top_score": p.top_score,
        }))
    }

    pub fn predict_multi_json(&self, b64: &str, topk: usize) -> Result<Value, String> {
        let t0 = Instant::now();
        let p = self.predict_computed(b64, topk.clamp(1, 100))?;
        let cands: Vec<Value> = p
            .prediction
            .candidates
            .iter()
            .map(|c| json!({"char": c.char, "score": c.score, "group": c.group}))
            .collect();
        Ok(json!({
            "ok": true,
            "models": ["big_model.json"],
            "results": [{
                "model": "big_model.json",
                "ok": true,
                "text": p.text,
                "score": format!("{:.4}", p.top_score),
                "native": true,
                "engine": "native-rust-sjrp-v1",
                "provider": p.prediction.provider_used,
                "candidates": cands,
            }],
            "primary": p.text,
            "engine": "native-rust-sjrp-v1",
            "provider": p.prediction.provider_used,
            "feature_ms": p.feature_ms,
            "score_ms": p.score_ms,
            "elapsed_ms": t0.elapsed().as_secs_f64() * 1000.0,
            "fallback_notes": p.prediction.fallback_notes,
        }))
    }

    pub fn predict_batch_json(&self, images: &[String], topk: usize) -> Result<Value, String> {
        if images.is_empty() {
            return Err("缺少 images 数组".to_string());
        }
        if images.len() > 512 {
            return Err("单次批量最多 512 张".to_string());
        }
        let topk = topk.clamp(1, 20);
        let n = images.len();
        let t0 = Instant::now();
        // 批量时按图像并行（外层 Rayon），组内打分不再嵌套并行，避免小任务调度开销。
        let inner_parallel = n == 1;
        let results: Vec<Value> = images
            .par_iter()
            .map(|b64| match self.predict_computed_with_parallel(b64, topk, inner_parallel) {
                Ok(p) => {
                    let cands: Vec<Value> = p
                        .prediction
                        .candidates
                        .iter()
                        .map(|c| json!({"char": c.char, "score": c.score, "group": c.group}))
                        .collect();
                    json!({
                        "ok": true,
                        "text": p.text,
                        "score": p.top_score,
                        "provider": p.prediction.provider_used,
                        "feature_ms": p.feature_ms,
                        "score_ms": p.score_ms,
                        "candidates": cands,
                    })
                }
                Err(e) => json!({"ok": false, "error": e}),
            })
            .collect();
        let total_ms = t0.elapsed().as_secs_f64() * 1000.0;
        Ok(json!({
            "ok": true,
            "count": n,
            "results": results,
            "engine": "native-rust-sjrp-v1",
            "provider": self.engine.accel.active_provider,
            "elapsed_ms": total_ms,
            "per_item_ms": total_ms / n as f64,
        }))
    }

    pub fn feature_predict_batch_json(&self, body: &Value) -> Result<Value, String> {
        let items = body
            .get("items")
            .and_then(|v| v.as_array())
            .ok_or("缺少 items 数组")?;
        if items.is_empty() {
            return Err("items 不能为空".to_string());
        }
        if items.len() > 512 {
            return Err("单次最多 512 个特征项".to_string());
        }
        let topk = body.get("topk").and_then(|v| v.as_u64()).map(|v| v as usize).unwrap_or(8).clamp(1, 128);
        let t0 = Instant::now();
        let n = items.len();
        let inner_parallel = n == 1;
        let parsed: Vec<(Option<Vec<f32>>, Option<Vec<f32>>, f32, f32)> = items
            .iter()
            .map(|it| {
                let g = match it.get("gray") {
                    Some(v) if !v.is_null() => Some(json_f32_vec(v).map_err(|e| format!("gray: {e}"))?),
                    _ => None,
                };
                let b = match it.get("binary") {
                    Some(v) if !v.is_null() => Some(json_f32_vec(v).map_err(|e| format!("binary: {e}"))?),
                    _ => None,
                };
                let wg = it.get("wGray").and_then(|v| v.as_f64()).unwrap_or(0.85) as f32;
                let wb = it.get("wBin").and_then(|v| v.as_f64()).unwrap_or(0.15) as f32;
                if g.is_none() && b.is_none() {
                    return Err("gray 与 binary 至少提供一个".to_string());
                }
                Ok((g, b, wg, wb))
            })
            .collect::<Result<Vec<_>, String>>()?;
        let run_one = |idx: usize, inner_par: bool| -> Result<Value, String> {
            let (ref g, ref b, wg, wb) = parsed[idx];
            let t = Instant::now();
            let cands = self.engine.predict_feature_pair_candidates(g.as_deref(), b.as_deref(), wg, wb, topk, inner_par)?;
            let top = cands.first().map(|c| c.score).unwrap_or(0.0);
            let text = cands.first().map(|c| c.char.clone()).unwrap_or_default();
            let cv: Vec<Value> = cands
                .iter()
                .map(|c| json!({"char": c.char, "score": c.score, "group": c.group}))
                .collect();
            let _ = t;
            Ok(json!({
                "ok": true,
                "text": text,
                "top_score": top,
                "candidates": cv,
            }))
        };
        let results: Vec<Value> = if inner_parallel {
            let mut v = Vec::with_capacity(n);
            for i in 0..n { v.push(run_one(i, true)?); }
            v
        } else {
            (0..n).into_par_iter().map(|i| run_one(i, false)).collect::<Result<Vec<_>, String>>()?
        };
        let total_ms = t0.elapsed().as_secs_f64() * 1000.0;
        Ok(json!({
            "ok": true,
            "count": n,
            "results": results,
            "engine": "native-rust-sjrp-v1",
            "provider": self.engine.accel.active_provider,
            "elapsed_ms": total_ms,
            "per_item_ms": total_ms / n as f64,
        }))
    }

    fn context_health_or_error(&self) -> Value {
        match &self.context {
            Some(c) => c.health_json(),
            None => json!({"ok": false, "available": false, "error": "未加载 model/line_block_context.json"}),
        }
    }

    fn context_analyze(&self, body: &Value) -> Result<Value, String> {
        let c = self.context.as_ref().ok_or("上下文模型未加载（model/line_block_context.json）")?;
        let gm = body.get("gm").unwrap_or(body);
        let opts = body.get("opts").or_else(|| body.get("options"));
        let ctx = body.get("ctx").or_else(|| body.get("context"));
        let res = c.analyze_with_body(gm, ctx, opts, body);
        let mut o = res.as_object().cloned().unwrap_or_default();
        o.insert("ok".to_string(), json!(true));
        Ok(Value::Object(o))
    }

    fn context_rescore(&self, body: &Value) -> Result<Value, String> {
        let c = self.context.as_ref().ok_or("上下文模型未加载（model/line_block_context.json）")?;
        let gm = body.get("gm").unwrap_or(body);
        let opts = body.get("opts").or_else(|| body.get("options"));
        let ctx = body.get("ctx").or_else(|| body.get("context"));
        let res = c.rescore_value(gm, ctx, opts, body);
        Ok(json!({"ok": true, "gm": res}))
    }

    fn context_rescore_sequence(&self, body: &Value) -> Result<Value, String> {
        let c = self.context.as_ref().ok_or("上下文模型未加载（model/line_block_context.json）")?;
        let items = body.get("items").unwrap_or(&Value::Null);
        let opts = body.get("opts").or_else(|| body.get("options"));
        Ok(c.rescore_sequence_value(items, opts, body))
    }

    fn context_encode_block(&self, body: &Value) -> Result<Value, String> {
        let c = self.context.as_ref().ok_or("上下文模型未加载（model/line_block_context.json）")?;
        let text = body.get("text").and_then(|v| v.as_str()).unwrap_or("");
        let enc = c.encode_block_value(text);
        let b64 = c.serialize_block_value(&enc)?;
        Ok(json!({"ok": true, "encoding": enc, "b64": b64}))
    }

    fn context_decode_block(&self, body: &Value) -> Result<Value, String> {
        let c = self.context.as_ref().ok_or("上下文模型未加载（model/line_block_context.json）")?;
        let (enc, text) = if let Some(encv) = body.get("encoding").filter(|v| v.is_object()) {
            (encv.clone(), c.decode_block_value(encv)?)
        } else {
            let b64 = body.get("b64").and_then(|v| v.as_str()).ok_or("缺少 b64 或 encoding")?;
            let e = c.deserialize_block_value(b64)?;
            let t = c.decode_block_value(&e)?;
            (e, t)
        };
        Ok(json!({"ok": true, "text": text, "encoding": enc}))
    }

    /// 统一路由分发：供 C ABI / 现有后端桥接层直接调用，覆盖全部原生路由。
    /// 返回 (HTTP 状态码, JSON 响应体)。
    pub fn dispatch(&self, method: &str, path: &str, body: &Value) -> (u16, Value) {
        let m = method.trim().to_ascii_uppercase();
        let p = path.split('?').next().unwrap_or(path).trim();
        match (m.as_str(), p) {
            ("GET", "/api/health") => (200, self.health_json()),
            ("GET", "/api/state") => (200, self.state_json()),
            ("GET", "/api/providers") | ("GET", "/api/native_accel/providers") => (200, self.providers_json()),
            ("GET", "/api/native_accel/status") => (200, self.native_accel_status_json()),
            ("GET", "/api/load_models") | ("POST", "/api/load_models") => (200, self.load_models_json()),
            ("POST", "/api/native_accel/score") => match self.score_json(body) {
                Ok(v) => (200, v),
                Err(e) => (400, json!({"ok": false, "error": e})),
            },
            ("POST", "/api/model_file_predict") | ("POST", "/api/predict_multi") => {
                let b64 = match body.get("image_base64").and_then(|v| v.as_str()) {
                    Some(v) if !v.trim().is_empty() => v,
                    _ => return (400, json!({"ok": false, "error": "缺少 image_base64"})),
                };
                let topk = body.get("topk").and_then(|v| v.as_u64()).map(|v| v as usize).unwrap_or(5);
                let res = if p == "/api/model_file_predict" {
                    self.model_file_predict_json(b64, topk)
                } else {
                    self.predict_multi_json(b64, topk)
                };
                match res {
                    Ok(v) => (200, v),
                    Err(e) => (400, json!({"ok": false, "error": e})),
                }
            }
            ("POST", "/api/feature_predict_batch") => match self.feature_predict_batch_json(body) {
                Ok(v) => (200, v),
                Err(e) => (400, json!({"ok": false, "error": e})),
            },
            ("GET", "/api/context/health") => (200, self.context_health_or_error()),
            ("POST", "/api/context/encode_block") => match self.context_encode_block(body) {
                Ok(v) => (200, v),
                Err(e) => (400, json!({"ok": false, "error": e})),
            },
            ("POST", "/api/context/decode_block") => match self.context_decode_block(body) {
                Ok(v) => (200, v),
                Err(e) => (400, json!({"ok": false, "error": e})),
            },
            ("POST", "/api/context/analyze") => match self.context_analyze(body) {
                Ok(v) => (200, v),
                Err(e) => (400, json!({"ok": false, "error": e})),
            },
            ("POST", "/api/context/rescore") => match self.context_rescore(body) {
                Ok(v) => (200, v),
                Err(e) => (400, json!({"ok": false, "error": e})),
            },
            ("POST", "/api/context/rescore_sequence") => match self.context_rescore_sequence(body) {
                Ok(v) => (200, v),
                Err(e) => (400, json!({"ok": false, "error": e})),
            },
            ("POST", "/api/predict_batch") => {
                let images: Vec<String> = body
                    .get("images")
                    .and_then(|v| v.as_array())
                    .map(|arr| arr.iter().filter_map(|x| x.as_str().map(|s| s.to_string())).collect())
                    .unwrap_or_default();
                let topk = body.get("topk").and_then(|v| v.as_u64()).map(|v| v as usize).unwrap_or(1);
                match self.predict_batch_json(&images, topk) {
                    Ok(v) => (200, v),
                    Err(e) => (400, json!({"ok": false, "error": e})),
                }
            }
            _ => (404, json!({"ok": false, "error": "not found", "service": "shuangji-backend-native", "path": p})),
        }
    }
}

fn json_f32_vec(v: &Value) -> Result<Vec<f32>, String> {
    let arr = v.as_array().ok_or("查询向量必须是一维数组")?;
    let mut out = Vec::with_capacity(arr.len());
    for x in arr {
        let f = x.as_f64().ok_or("向量元素必须是数字")? as f32;
        if !f.is_finite() {
            return Err("向量包含非有限值".to_string());
        }
        out.push(f);
    }
    Ok(out)
}

pub fn decode_image_b64(b64: &str) -> Result<RgbImage, String> {
    let s = b64.trim();
    let s = if s.starts_with("data:") {
        match s.split_once(',') {
            Some((_, body)) => body,
            None => return Err("data URL 格式非法".to_string()),
        }
    } else {
        s
    };
    let raw = base64::engine::general_purpose::STANDARD
        .decode(s)
        .map_err(|e| format!("base64 解码失败：{e}"))?;
    let img = image::load_from_memory(&raw).map_err(|e| format!("图片解码失败：{e}"))?;
    Ok(img.to_rgb8())
}

pub fn detect_root() -> PathBuf {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd);
    }
    if let Ok(exe) = std::env::current_exe() {
        let mut p = exe.as_path();
        while let Some(parent) = p.parent() {
            candidates.push(parent.to_path_buf());
            p = parent;
        }
    }
    for c in &candidates {
        if c.join("web").join("big_model_runtime.bin.gz").exists() {
            return c.clone();
        }
    }
    candidates.into_iter().next().unwrap_or_else(|| PathBuf::from("."))
}

pub fn read_config_api_key(root: &Path) -> Option<String> {
    let p = root.join("config.json");
    let raw = std::fs::read_to_string(p).ok()?;
    let v: Value = serde_json::from_str(&raw).ok()?;
    let auth = v.get("backend")?.get("auth")?;
    let enabled = auth.get("enabled").and_then(|x| x.as_bool()).unwrap_or(true);
    if !enabled {
        return None;
    }
    auth.get("apiKey")
        .and_then(|x| x.as_str())
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
}

pub fn now_string() -> String {
    let secs = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0);
    let days = secs.div_euclid(86400);
    let rem = secs.rem_euclid(86400);
    let h = rem / 3600;
    let m = (rem % 3600) / 60;
    let s = rem % 60;
    let z = days + 719468;
    let era = if z >= 0 { z } else { z - 146096 }.div_euclid(146097);
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let month = mp + if mp < 10 { 3 } else { -9 };
    let year = y + if month <= 2 { 1 } else { 0 };
    format!("{year:04}-{month:02}-{d:02} {h:02}:{m:02}:{s:02} UTC")
}

fn count_dataset_dirs(root: &Path) -> usize {
    let dd = root.join("dataset");
    std::fs::read_dir(dd)
        .map(|rd| rd.flatten().filter(|e| e.path().is_dir()).count())
        .unwrap_or(0)
}

fn count_model_files(root: &Path) -> usize {
    let md = root.join("model");
    std::fs::read_dir(md)
        .map(|rd| {
            rd.flatten()
                .filter(|e| {
                    e.path().is_file()
                        && e.path()
                            .extension()
                            .and_then(|x| x.to_str())
                            .map(|x| x == "json")
                            .unwrap_or(false)
                })
                .count()
        })
        .unwrap_or(0)
}

async fn auth_middleware(State(state): State<Arc<NativeService>>, req: Request, next: Next) -> Response {
    let path = req.uri().path().to_string();
    let public = path == "/api/health" || path == "/api/native_accel/providers" || path == "/api/providers";
    if let Some(key) = &state.api_key {
        if !public && req.method() != axum::http::Method::OPTIONS {
            let headers = req.headers();
            let supplied = headers
                .get("x-api-key")
                .and_then(|v| v.to_str().ok())
                .map(|s| s.trim().to_string())
                .or_else(|| {
                    headers
                        .get("authorization")
                        .and_then(|v| v.to_str().ok())
                        .and_then(|s| s.strip_prefix("Bearer ").or_else(|| s.strip_prefix("bearer ")))
                        .map(|s| s.trim().to_string())
                })
                .unwrap_or_default();
            if !constant_time_eq(supplied.as_bytes(), key.as_bytes()) {
                return (
                    StatusCode::UNAUTHORIZED,
                    Json(json!({"ok": false, "error": "unauthorized: 需要有效的 API Key（请求头 X-API-Key 或 Authorization: Bearer）", "auth_required": true})),
                )
                    .into_response();
            }
        }
    }
    next.run(req).await
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for i in 0..a.len() {
        diff |= a[i] ^ b[i];
    }
    diff == 0
}

#[derive(Deserialize)]
struct PredictReq {
    image_base64: Option<String>,
    #[serde(default)]
    topk: Option<usize>,
}

#[derive(Deserialize)]
struct BatchReq {
    images: Option<Vec<String>>,
    #[serde(default)]
    topk: Option<usize>,
}

async fn health(State(state): State<Arc<NativeService>>) -> Json<Value> {
    Json(state.health_json())
}

async fn state_info(State(state): State<Arc<NativeService>>) -> Json<Value> {
    Json(state.state_json())
}

async fn load_models(State(state): State<Arc<NativeService>>) -> Json<Value> {
    Json(state.load_models_json())
}

async fn providers(State(state): State<Arc<NativeService>>) -> Json<Value> {
    Json(state.providers_json())
}

async fn native_accel_status(State(state): State<Arc<NativeService>>) -> Json<Value> {
    Json(state.native_accel_status_json())
}

async fn native_accel_score(
    State(state): State<Arc<NativeService>>,
    Json(req): Json<Value>,
) -> Response {
    let t0 = Instant::now();
    let res = tokio::task::spawn_blocking(move || state.score_json(&req)).await;
    match res {
        Ok(Ok(mut v)) => {
            if let Some(obj) = v.as_object_mut() {
                obj.insert("elapsed_ms".to_string(), json!(t0.elapsed().as_secs_f64() * 1000.0));
            }
            Json(v).into_response()
        }
        Ok(Err(e)) => (StatusCode::BAD_REQUEST, Json(json!({"ok": false, "error": e}))).into_response(),
        Err(e) => (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"ok": false, "error": format!("评分任务失败：{e}")}))).into_response(),
    }
}

async fn model_file_predict(
    State(state): State<Arc<NativeService>>,
    Json(req): Json<PredictReq>,
) -> Response {
    let b64 = match req.image_base64 {
        Some(v) if !v.trim().is_empty() => v,
        _ => return (StatusCode::BAD_REQUEST, Json(json!({"ok": false, "error": "缺少 image_base64"}))).into_response(),
    };
    let topk = req.topk.unwrap_or(5);
    let res = tokio::task::spawn_blocking(move || state.model_file_predict_json(&b64, topk)).await;
    match res {
        Ok(Ok(v)) => Json(v).into_response(),
        Ok(Err(e)) => (StatusCode::BAD_REQUEST, Json(json!({"ok": false, "error": e}))).into_response(),
        Err(e) => (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"ok": false, "error": format!("推理任务失败：{e}")}))).into_response(),
    }
}

async fn predict_multi(
    State(state): State<Arc<NativeService>>,
    Json(req): Json<PredictReq>,
) -> Response {
    let b64 = match req.image_base64 {
        Some(v) if !v.trim().is_empty() => v,
        _ => return (StatusCode::BAD_REQUEST, Json(json!({"ok": false, "error": "缺少 image_base64"}))).into_response(),
    };
    let topk = req.topk.unwrap_or(5);
    let res = tokio::task::spawn_blocking(move || state.predict_multi_json(&b64, topk)).await;
    match res {
        Ok(Ok(v)) => Json(v).into_response(),
        Ok(Err(e)) => (StatusCode::BAD_REQUEST, Json(json!({"ok": false, "error": e}))).into_response(),
        Err(e) => (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"ok": false, "error": format!("推理任务失败：{e}")}))).into_response(),
    }
}

async fn predict_batch(
    State(state): State<Arc<NativeService>>,
    Json(req): Json<BatchReq>,
) -> Response {
    let images = match req.images {
        Some(v) if !v.is_empty() => v,
        _ => return (StatusCode::BAD_REQUEST, Json(json!({"ok": false, "error": "缺少 images 数组"}))).into_response(),
    };
    let topk = req.topk.unwrap_or(1);
    let res = tokio::task::spawn_blocking(move || state.predict_batch_json(&images, topk)).await;
    match res {
        Ok(Ok(v)) => Json(v).into_response(),
        Ok(Err(e)) => (StatusCode::BAD_REQUEST, Json(json!({"ok": false, "error": e}))).into_response(),
        Err(e) => (StatusCode::INTERNAL_SERVER_ERROR, Json(json!({"ok": false, "error": format!("批量任务失败：{e}")}))).into_response(),
    }
}

async fn dispatch_get(State(state): State<Arc<NativeService>>, uri: axum::http::Uri) -> Response {
    let (st, v) = state.dispatch("GET", uri.path(), &json!({}));
    (StatusCode::from_u16(st).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR), Json(v)).into_response()
}

async fn dispatch_post(
    State(state): State<Arc<NativeService>>,
    uri: axum::http::Uri,
    Json(body): Json<Value>,
) -> Response {
    let (st, v) = state.dispatch("POST", uri.path(), &body);
    (StatusCode::from_u16(st).unwrap_or(StatusCode::INTERNAL_SERVER_ERROR), Json(v)).into_response()
}

async fn fallback_not_found() -> Response {
    (StatusCode::NOT_FOUND, Json(json!({"ok": false, "error": "not found", "service": "shuangji-backend-native"}))).into_response()
}

/// 构建可直接运行的完整原生路由（带鉴权中间件、CORS、请求体上限）。
/// 现有 Rust/Axum 后端可直接 `.merge(native_router(service))` 或作为独立服务运行。
pub fn native_router(state: Arc<NativeService>) -> Router {
    let cors = CorsLayer::new()
        .allow_origin(Any)
        .allow_headers(Any)
        .allow_methods(Any);
    Router::new()
        .route("/api/health", get(health))
        .route("/api/state", get(state_info))
        .route("/api/load_models", post(load_models).get(load_models))
        .route("/api/providers", get(providers))
        .route("/api/native_accel/providers", get(providers))
        .route("/api/native_accel/status", get(native_accel_status))
        .route("/api/native_accel/score", post(native_accel_score))
        .route("/api/model_file_predict", post(model_file_predict))
        .route("/api/predict_multi", post(predict_multi))
        .route("/api/predict_batch", post(predict_batch))
        .route("/api/feature_predict_batch", post(dispatch_post))
        .route("/api/context/health", get(dispatch_get))
        .route("/api/context/encode_block", post(dispatch_post))
        .route("/api/context/decode_block", post(dispatch_post))
        .route("/api/context/analyze", post(dispatch_post))
        .route("/api/context/rescore", post(dispatch_post))
        .route("/api/context/rescore_sequence", post(dispatch_post))
        .fallback(fallback_not_found)
        .layer(middleware::from_fn_with_state(state.clone(), auth_middleware))
        .layer(DefaultBodyLimit::max(64 * 1024 * 1024))
        .layer(cors)
        .with_state(state)
}
