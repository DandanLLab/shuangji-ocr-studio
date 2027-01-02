//! 面向现有 Python / Node / C 后端的原生动态库 C ABI。
//!
//! 现有后端（如 Python `backend/server.py`）只需加载 `libshuangji_backend_native.so`，
//! 调用 `shuangji_native_create(config_json)` 拿到句柄，再通过 `shuangji_native_call`
//! 把任意原生路由（/api/health、/api/state、/api/model_file_predict、/api/predict_multi、
//! /api/native_accel/status、/api/native_accel/score 等）统一转发进来，即可直接复用原生模型与加速内核。
use crate::accel::RequestedProvider;
use crate::{detect_root, read_config_api_key, NativeService};
use serde_json::{json, Value};
use std::cell::RefCell;
use std::ffi::{CStr, CString};
use std::os::raw::c_char;
use std::panic::{catch_unwind, AssertUnwindSafe};
use std::path::PathBuf;
use std::sync::Arc;

pub struct NativeHandle {
    pub service: Arc<NativeService>,
}

thread_local! {
    static LAST_ERROR: RefCell<String> = const { RefCell::new(String::new()) };
}

fn set_last_error(e: String) {
    LAST_ERROR.with(|cell| *cell.borrow_mut() = e);
}

fn make_c_string(s: String) -> *mut c_char {
    match CString::new(s) {
        Ok(c) => c.into_raw(),
        Err(_) => CString::new("{\"ok\":false,\"error\":\"string contained NUL\"}")
            .map(|c| c.into_raw())
            .unwrap_or(std::ptr::null_mut()),
    }
}

fn read_opt_cstr(ptr: *const c_char) -> Option<String> {
    if ptr.is_null() {
        return None;
    }
    unsafe { CStr::from_ptr(ptr) }
        .to_str()
        .ok()
        .map(|s| s.to_string())
}

#[no_mangle]
pub extern "C" fn shuangji_native_version() -> *const c_char {
    concat!(env!("CARGO_PKG_VERSION"), "\0").as_ptr() as *const c_char
}

#[no_mangle]
pub extern "C" fn shuangji_native_last_error() -> *mut c_char {
    let msg = LAST_ERROR.with(|cell| cell.borrow().clone());
    make_c_string(msg)
}

/// 创建原生后端句柄；config_json 可为空，或传入：
/// `{"root": "...", "model": "...", "provider": "auto|cpu|gpu|npu", "plugin": "...", "api_key": "..."}`
/// 成功返回非空句柄，失败返回 NULL（错误信息通过 shuangji_native_last_error 获取）。
#[no_mangle]
pub extern "C" fn shuangji_native_create(config_json: *const c_char) -> *mut NativeHandle {
    let result = catch_unwind(AssertUnwindSafe(|| -> Result<*mut NativeHandle, String> {
        let cfg: Value = match read_opt_cstr(config_json) {
            Some(s) if !s.trim().is_empty() => serde_json::from_str(&s).map_err(|e| format!("config_json 解析失败：{e}"))?,
            _ => json!({}),
        };
        let root = cfg
            .get("root")
            .and_then(|v| v.as_str())
            .filter(|s| !s.trim().is_empty())
            .map(PathBuf::from)
            .or_else(|| std::env::var("SHUANGJI_ROOT").ok().map(PathBuf::from))
            .unwrap_or_else(detect_root);
        let model = cfg
            .get("model")
            .and_then(|v| v.as_str())
            .filter(|s| !s.trim().is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| root.join("web").join("big_model_runtime.bin.gz"));
        let provider_str: String = cfg
            .get("provider")
            .and_then(|v| v.as_str())
            .map(|s| s.to_string())
            .or_else(|| std::env::var("SHUANGJI_ACCEL_PROVIDER").ok())
            .unwrap_or_else(|| "auto".to_string());
        let provider = RequestedProvider::parse(&provider_str);
        let plugin = cfg
            .get("plugin")
            .and_then(|v| v.as_str())
            .map(|s| s.to_string())
            .or_else(|| std::env::var("SHUANGJI_ACCEL_LIB").ok());
        let api_key = cfg
            .get("api_key")
            .and_then(|v| v.as_str())
            .map(|s| s.trim().to_string())
            .filter(|s| !s.is_empty())
            .or_else(|| std::env::var("SHUANGJI_NATIVE_API_KEY").ok().filter(|s| !s.trim().is_empty()))
            .or_else(|| read_config_api_key(&root));
        let service = NativeService::load(root, model, provider, plugin.as_deref(), api_key)?;
        Ok(Box::into_raw(Box::new(NativeHandle {
            service: Arc::new(service),
        })))
    }));
    match result {
        Ok(Ok(ptr)) => ptr,
        Ok(Err(e)) => {
            set_last_error(e);
            std::ptr::null_mut()
        }
        Err(_) => {
            set_last_error("原生后端创建时发生 panic".to_string());
            std::ptr::null_mut()
        }
    }
}

#[no_mangle]
pub extern "C" fn shuangji_native_destroy(handle: *mut NativeHandle) {
    if handle.is_null() {
        return;
    }
    let _ = catch_unwind(AssertUnwindSafe(|| unsafe {
        drop(Box::from_raw(handle));
    }));
}

/// 统一路由调用：返回 JSON 文本文符串（通过 shuangji_native_free_string 释放），格式：
/// `{"status": 200, "ok": true, "body": {...}}` 或 `{"status": 400, "ok": false, "error": "..."}`。
#[no_mangle]
pub extern "C" fn shuangji_native_call(
    handle: *mut NativeHandle,
    method: *const c_char,
    endpoint: *const c_char,
    body_json: *const c_char,
) -> *mut c_char {
    let result = catch_unwind(AssertUnwindSafe(|| -> String {
        if handle.is_null() {
            return json!({"status": 500, "ok": false, "error": "原生后端句柄为空"}).to_string();
        }
        let method_s = read_opt_cstr(method).unwrap_or_else(|| "GET".to_string());
        let endpoint_s = match read_opt_cstr(endpoint) {
            Some(v) if !v.trim().is_empty() => v,
            _ => return json!({"status": 400, "ok": false, "error": "缺少 endpoint"}).to_string(),
        };
        let body: Value = match read_opt_cstr(body_json) {
            Some(s) if !s.trim().is_empty() => match serde_json::from_str(&s) {
                Ok(v) => v,
                Err(e) => return json!({"status": 400, "ok": false, "error": format!("请求体 JSON 解析失败：{e}")}).to_string(),
            },
            _ => json!({}),
        };
        let service = unsafe { &(*handle).service };
        let (status, resp) = service.dispatch(&method_s, &endpoint_s, &body);
        if (200..300).contains(&status) {
            json!({"status": status, "ok": true, "body": resp}).to_string()
        } else {
            json!({"status": status, "ok": false, "error": resp.get("error").and_then(|v| v.as_str()).unwrap_or("native dispatch failed"), "body": resp}).to_string()
        }
    }));
    match result {
        Ok(s) => make_c_string(s),
        Err(_) => make_c_string(json!({"status": 500, "ok": false, "error": "原生调用发生 panic"}).to_string()),
    }
}

#[no_mangle]
pub extern "C" fn shuangji_native_free_string(ptr: *mut c_char) {
    if ptr.is_null() {
        return;
    }
    unsafe {
        let _ = CString::from_raw(ptr);
    }
}
