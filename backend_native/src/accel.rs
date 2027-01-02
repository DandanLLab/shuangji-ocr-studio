//! 原生加速设备探测与可插拔 GPU/NPU 插件加载。
//!
//! 设计目标：
//! - CPU：内置 Rust + Rayon 原生内核（无 JS/Python 解释层）；
//! - GPU / NPU：通过稳定的 C ABI 原生插件接入（CUDA/OpenCL/Vulkan/Metal/昇腾 ACL/高通常见 NPU 等由插件实现），
//!   后端自动探测设备与运行时，按 `--provider auto|cpu|gpu|npu` 选择，缺失时诚实回退 CPU 并写清原因。
use libloading::{Library, Symbol};
use serde::Serialize;
use std::ffi::CStr;
use std::os::raw::c_char;
use std::path::{Path, PathBuf};
use std::sync::Arc;

pub type ScoreFn = unsafe extern "C" fn(
    query: *const f32,
    corpus: *const u8,
    norms: *const f32,
    count: u32,
    dim: u32,
    topk: u32,
    out_indices: *mut u32,
    out_scores: *mut f32,
) -> i32;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum RequestedProvider {
    Auto,
    Cpu,
    Gpu,
    Npu,
}

impl RequestedProvider {
    pub fn parse(s: &str) -> Self {
        match s.trim().to_ascii_lowercase().as_str() {
            "cpu" => Self::Cpu,
            "gpu" => Self::Gpu,
            "npu" => Self::Npu,
            _ => Self::Auto,
        }
    }
    pub fn as_str(&self) -> &'static str {
        match self {
            Self::Auto => "auto",
            Self::Cpu => "cpu",
            Self::Gpu => "gpu",
            Self::Npu => "npu",
        }
    }
}

pub struct Plugin {
    // 保留 Library 生命周期；插件函数指针在 Arc<Plugin> 存活期间有效。
    _lib: Library,
    pub score: ScoreFn,
    pub provider_kind: String,
    pub provider_label: String,
    pub info: String,
    pub path: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct PluginInfo {
    pub provider: String,
    pub kind: String,
    pub path: String,
    pub info: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct CpuInfo {
    pub available: bool,
    pub provider: String,
    pub cores: usize,
    pub arch: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct DeviceDetail {
    pub available: bool,
    pub present: bool,
    pub backend: String,
    pub devices: Vec<String>,
    pub runtimes: Vec<String>,
    pub plugin_ready: bool,
    pub reason: String,
}

#[derive(Debug, Clone, Serialize)]
pub struct DeviceCaps {
    pub cpu: CpuInfo,
    pub gpu: DeviceDetail,
    pub npu: DeviceDetail,
    pub active_provider: String,
    pub requested_provider: String,
    pub plugin: Option<PluginInfo>,
    pub plugin_load_errors: Vec<String>,
    pub selection_note: String,
}

pub struct AccelRuntime {
    pub plugin: Option<Arc<Plugin>>,
    pub active_provider: String,
    pub requested: RequestedProvider,
    pub caps: DeviceCaps,
}

fn path_exists(p: &Path) -> bool {
    p.exists()
}

fn collect_devices(patterns: &[&str]) -> Vec<String> {
    let mut out = Vec::new();
    // 直接绝对路径模式（不含通配符）逐个检查
    for pat in patterns {
        if !pat.contains('*') {
            if path_exists(Path::new(pat)) {
                out.push((*pat).to_string());
            }
            continue;
        }
        if let Some((dir, prefix)) = pat.rsplit_once('/') {
            if let Ok(rd) = std::fs::read_dir(dir) {
                for ent in rd.flatten() {
                    let name = ent.file_name().to_string_lossy().to_string();
                    if name.starts_with(prefix) {
                        out.push(format!("{}/{}", dir, name));
                    }
                }
            }
        }
    }
    out.sort();
    out.dedup();
    out
}

fn search_dirs() -> Vec<PathBuf> {
    let mut dirs: Vec<PathBuf> = Vec::new();
    for k in ["LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "PATH"] {
        if let Ok(v) = std::env::var(k) {
            for part in v.split(if cfg!(windows) { ';' } else { ':' }) {
                if !part.trim().is_empty() {
                    dirs.push(PathBuf::from(part));
                }
            }
        }
    }
    #[cfg(target_os = "linux")]
    for d in [
        "/usr/lib",
        "/usr/lib64",
        "/usr/local/lib",
        "/usr/lib/x86_64-linux-gnu",
        "/usr/lib/aarch64-linux-gnu",
        "/usr/local/cuda/lib64",
        "/opt/rocm/lib",
        "/usr/local/Ascend/ascend-toolkit/latest/lib64",
    ] {
        dirs.push(PathBuf::from(d));
    }
    #[cfg(target_os = "macos")]
    for d in ["/usr/lib", "/usr/local/lib", "/opt/homebrew/lib"] {
        dirs.push(PathBuf::from(d));
    }
    #[cfg(target_os = "windows")]
    {
        if let Ok(w) = std::env::var("SystemRoot") {
            dirs.push(PathBuf::from(w).join("System32"));
        }
    }
    dirs
}

fn find_runtime(names: &[&str]) -> Vec<String> {
    let dirs = search_dirs();
    let mut out = Vec::new();
    for name in names {
        for d in &dirs {
            let p = d.join(name);
            if p.exists() {
                out.push(p.to_string_lossy().to_string());
                break;
            }
        }
    }
    out
}

fn detect_gpu(parent_dirs: &[PathBuf]) -> DeviceDetail {
    let mut devices = collect_devices(&[
        "/dev/nvidia0",
        "/dev/nvidia1",
        "/dev/dri/renderD*",
        "/dev/kfd",
    ]);
    if let Ok(v) = std::env::var("CUDA_VISIBLE_DEVICES") {
        if !v.trim().is_empty() && v.trim() != "-1" {
            devices.push(format!("CUDA_VISIBLE_DEVICES={}", v));
        }
    }
    for d in parent_dirs {
        for name in ["libshuangji_accel_gpu.so", "libshuangji_accel_gpu.dylib", "shuangji_accel_gpu.dll"] {
            let p = d.join(name);
            if p.exists() {
                devices.push(p.to_string_lossy().to_string());
            }
        }
    }
    let runtimes = find_runtime(&[
        "libcuda.so.1",
        "libcuda.so",
        "libOpenCL.so.1",
        "libOpenCL.so",
        "libvulkan.so.1",
        "libvulkan.so",
        "libdrm.so.2",
        "nvcuda.dll",
        "OpenCL.dll",
        "vulkan-1.dll",
    ]);
    let present = !devices.is_empty() || !runtimes.is_empty();
    DeviceDetail {
        available: false, // 由插件加载后回填
        present,
        backend: if runtimes.iter().any(|x| x.contains("cuda") || x.contains("nvcuda")) {
            "cuda/plugin-abi".to_string()
        } else if runtimes.iter().any(|x| x.to_lowercase().contains("opencl")) {
            "opencl/plugin-abi".to_string()
        } else if runtimes.iter().any(|x| x.to_lowercase().contains("vulkan")) {
            "vulkan/plugin-abi".to_string()
        } else {
            "plugin-abi".to_string()
        },
        devices,
        runtimes,
        plugin_ready: false,
        reason: String::new(),
    }
}

fn detect_npu(parent_dirs: &[PathBuf]) -> DeviceDetail {
    let mut devices = collect_devices(&[
        "/dev/davinci0",
        "/dev/davinci1",
        "/dev/npu0",
        "/dev/npu1",
        "/dev/rknpu0",
        "/dev/accel*",
    ]);
    for k in [
        "ASCEND_RT_VISIBLE_DEVICES",
        "NPU_VISIBLE_DEVICES",
        "SHUANGJI_NPU_DEVICE",
        "QNN_DEVICE",
    ] {
        if let Ok(v) = std::env::var(k) {
            if !v.trim().is_empty() {
                devices.push(format!("{}={}", k, v));
            }
        }
    }
    for d in parent_dirs {
        for name in ["libshuangji_accel_npu.so", "libshuangji_accel_npu.dylib", "shuangji_accel_npu.dll"] {
            let p = d.join(name);
            if p.exists() {
                devices.push(p.to_string_lossy().to_string());
            }
        }
    }
    let runtimes = find_runtime(&[
        "libascendcl.so",
        "libhiai.so",
        "libQnnHtp.so",
        "libsnpe.so",
        "libneuralnetworks.so",
        "libnnapi.so",
        "CoreML.framework",
        "libedgetpu.so.1",
    ]);
    let present = !devices.is_empty() || !runtimes.is_empty();
    DeviceDetail {
        available: false,
        present,
        backend: if runtimes.iter().any(|x| x.contains("ascend")) {
            "ascend-acl/plugin-abi".to_string()
        } else if runtimes.iter().any(|x| x.contains("Qnn") || x.contains("snpe")) {
            "qualcomm/plugin-abi".to_string()
        } else if runtimes.iter().any(|x| x.to_lowercase().contains("nnapi") || x.contains("neuralnetworks")) {
            "nnapi/plugin-abi".to_string()
        } else {
            "plugin-abi".to_string()
        },
        devices,
        runtimes,
        plugin_ready: false,
        reason: String::new(),
    }
}

unsafe fn read_cstr(p: *const c_char) -> String {
    if p.is_null() {
        return String::new();
    }
    CStr::from_ptr(p).to_string_lossy().trim().to_string()
}

fn try_load_plugin(path: &Path) -> Result<Plugin, String> {
    if !path.exists() {
        return Err(format!("插件不存在：{}", path.display()));
    }
    let lib = unsafe { Library::new(path) }.map_err(|e| format!("加载失败 {}：{e}", path.display()))?;
    let provider_fn: Symbol<unsafe extern "C" fn() -> *const c_char> =
        unsafe { lib.get(b"shuangji_accel_provider\0") }.map_err(|e| format!("缺少 shuangji_accel_provider: {e}"))?;
    let score_sym: Symbol<ScoreFn> =
        unsafe { lib.get(b"shuangji_accel_score\0") }.map_err(|e| format!("缺少 shuangji_accel_score: {e}"))?;
    let provider_raw = unsafe { provider_fn() };
    let provider_label = unsafe { read_cstr(provider_raw) };
    if provider_label.is_empty() {
        return Err("shuangji_accel_provider 返回空字符串".to_string());
    }
    let info = if let Ok(info_fn) = unsafe { lib.get::<unsafe extern "C" fn() -> *const c_char>(b"shuangji_accel_info\0") } {
        let p = unsafe { info_fn() };
        unsafe { read_cstr(p) }
    } else {
        String::new()
    };
    let kind = provider_label.split(':').next().unwrap_or("").to_lowercase();
    if !matches!(kind.as_str(), "cpu" | "gpu" | "npu") {
        return Err(format!("无法识别插件 provider 前缀：{provider_label}（应为 cpu:... / gpu:... / npu:...）"));
    }
    let score = *score_sym;
    Ok(Plugin {
        _lib: lib,
        score,
        provider_kind: kind,
        provider_label,
        info,
        path: path.to_string_lossy().to_string(),
    })
}

pub fn init_accel(root: &Path, requested: RequestedProvider, plugin_arg: Option<&str>) -> AccelRuntime {
    let parent_dirs = vec![
        root.join("backend_native").join("plugins"),
        root.join("backend_native"),
        root.join("."),
    ];
    let mut errors: Vec<String> = Vec::new();
    let mut plugin: Option<Arc<Plugin>> = None;
    let explicit_path = plugin_arg
        .map(|s| s.to_string())
        .filter(|s| !s.trim().is_empty())
        .or_else(|| std::env::var("SHUANGJI_ACCEL_LIB").ok().filter(|s| !s.trim().is_empty()));
    if let Some(p) = explicit_path {
        match try_load_plugin(Path::new(&p)) {
            Ok(pl) => plugin = Some(Arc::new(pl)),
            Err(e) => errors.push(e),
        }
    } else {
        // 按请求/自动探测尝试约定目录下的平台插件
        let mut candidates: Vec<PathBuf> = Vec::new();
        if matches!(requested, RequestedProvider::Gpu | RequestedProvider::Auto) {
            candidates.push(parent_dirs[0].join("libshuangji_accel_gpu.so"));
            candidates.push(parent_dirs[0].join("libshuangji_accel_gpu.dylib"));
            candidates.push(parent_dirs[0].join("shuangji_accel_gpu.dll"));
        }
        if matches!(requested, RequestedProvider::Npu | RequestedProvider::Auto) {
            candidates.push(parent_dirs[0].join("libshuangji_accel_npu.so"));
            candidates.push(parent_dirs[0].join("libshuangji_accel_npu.dylib"));
            candidates.push(parent_dirs[0].join("shuangji_accel_npu.dll"));
        }
        for c in candidates {
            if c.exists() {
                match try_load_plugin(&c) {
                    Ok(pl) => {
                        plugin = Some(Arc::new(pl));
                        break;
                    }
                    Err(e) => errors.push(e),
                }
            }
        }
    }
    let mut gpu = detect_gpu(&parent_dirs);
    let mut npu = detect_npu(&parent_dirs);
    let mut plugin_info = None;
    if let Some(pl) = &plugin {
        plugin_info = Some(PluginInfo {
            provider: pl.provider_label.clone(),
            kind: pl.provider_kind.clone(),
            path: pl.path.clone(),
            info: pl.info.clone(),
        });
        match pl.provider_kind.as_str() {
            "gpu" => {
                gpu.plugin_ready = true;
                gpu.available = true;
            }
            "npu" => {
                npu.plugin_ready = true;
                npu.available = true;
            }
            _ => {}
        }
    }
    if !gpu.available {
        gpu.reason = if gpu.present {
            "检测到 GPU 设备/运行时线索，但未加载 GPU 原生加速插件（ShuangjiAccel ABI）；回退 CPU".to_string()
        } else {
            "未检测到 GPU 设备或 CUDA/OpenCL/Vulkan 运行时；回退 CPU".to_string()
        };
    } else {
        gpu.reason = "已加载 GPU 原生加速插件".to_string();
    }
    if !npu.available {
        npu.reason = if npu.present {
            "检测到 NPU 设备/运行时线索，但未加载 NPU 原生加速插件（ShuangjiAccel ABI）；回退 CPU".to_string()
        } else {
            "未检测到 NPU 设备或昇腾/高通/NNAPI/CoreML 运行时；回退 CPU".to_string()
        };
    } else {
        npu.reason = "已加载 NPU 原生加速插件".to_string();
    }

    let cores = std::thread::available_parallelism().map(|n| n.get()).unwrap_or(1);
    let cpu = CpuInfo {
        available: true,
        provider: "cpu-rust".to_string(),
        cores,
        arch: std::env::consts::ARCH.to_string(),
    };
    let (active_provider, selection_note) = match requested {
        RequestedProvider::Cpu => ("cpu-rust".to_string(), "按参数选择 CPU（内置 Rust/Rayon 原生内核）".to_string()),
        RequestedProvider::Gpu => match &plugin {
            Some(pl) if pl.provider_kind == "gpu" => (pl.provider_label.clone(), "按参数选择 GPU 原生插件".to_string()),
            _ => ("cpu-rust".to_string(), "请求 GPU，但未加载 GPU 原生插件；已回退 CPU".to_string()),
        },
        RequestedProvider::Npu => match &plugin {
            Some(pl) if pl.provider_kind == "npu" => (pl.provider_label.clone(), "按参数选择 NPU 原生插件".to_string()),
            _ => ("cpu-rust".to_string(), "请求 NPU，但未加载 NPU 原生插件；已回退 CPU".to_string()),
        },
        RequestedProvider::Auto => match &plugin {
            Some(pl) => (pl.provider_label.clone(), format!("auto 命中已加载原生插件（{}）", pl.provider_label)),
            None => ("cpu-rust".to_string(), "auto 未发现可用 GPU/NPU 插件，使用内置 CPU 原生内核".to_string()),
        },
    };
    let caps = DeviceCaps {
        cpu,
        gpu,
        npu,
        active_provider: active_provider.clone(),
        requested_provider: requested.as_str().to_string(),
        plugin: plugin_info,
        plugin_load_errors: errors,
        selection_note: selection_note.clone(),
    };
    AccelRuntime {
        plugin,
        active_provider,
        requested,
        caps,
    }
}

/// 调用插件对一组 u8 原型矩阵做余弦 top-k；返回 (score, row_index) 列表。
/// 插件返回非 0、索引越界或分数非有限值时返回 Err，由调用方回退 CPU。
pub fn plugin_score_group(
    plugin: &Plugin,
    query: &[f32],
    corpus: &[u8],
    norms: &[f32],
    count: usize,
    dim: usize,
    topk: usize,
) -> Result<Vec<(f32, u32)>, String> {
    let k = topk.min(count);
    if k == 0 {
        return Ok(Vec::new());
    }
    let mut out_idx = vec![0u32; k];
    let mut out_scores = vec![0f32; k];
    let rc = unsafe {
        (plugin.score)(
            query.as_ptr(),
            corpus.as_ptr(),
            norms.as_ptr(),
            count as u32,
            dim as u32,
            k as u32,
            out_idx.as_mut_ptr(),
            out_scores.as_mut_ptr(),
        )
    };
    if rc != 0 {
        return Err(format!("插件 {} 返回错误码 {rc}", plugin.provider_label));
    }
    let mut out = Vec::with_capacity(k);
    for i in 0..k {
        let idx = out_idx[i];
        let sc = out_scores[i];
        if idx as usize >= count || !sc.is_finite() {
            return Err(format!("插件 {} 输出非法: idx={idx}, score={sc}", plugin.provider_label));
        }
        out.push((sc, idx));
    }
    out.sort_by(|a, b| b.0.total_cmp(&a.0).then(a.1.cmp(&b.1)));
    Ok(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn requested_provider_parsing() {
        assert_eq!(RequestedProvider::parse("GPU"), RequestedProvider::Gpu);
        assert_eq!(RequestedProvider::parse("npu"), RequestedProvider::Npu);
        assert_eq!(RequestedProvider::parse("cpu"), RequestedProvider::Cpu);
        assert_eq!(RequestedProvider::parse("other"), RequestedProvider::Auto);
    }
}
