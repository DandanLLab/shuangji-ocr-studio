//! 霜迹 OCR 工坊 · 纯原生后端独立服务入口。
//! 核心能力全部在 `shuangji_backend_native` 库里（也可作为动态库被现有 Python/Node 后端加载）。
use base64::Engine as _;
use serde_json::json;
use shuangji_backend_native::accel::RequestedProvider;
use shuangji_backend_native::{
    detect_root, native_router, read_config_api_key, NativeService,
};
use std::net::SocketAddr;
use std::path::PathBuf;
use std::sync::Arc;

#[derive(Debug)]
struct Cli {
    host: String,
    port: u16,
    root: PathBuf,
    model: PathBuf,
    provider: RequestedProvider,
    plugin: Option<String>,
    api_key: Option<String>,
    threads: Option<usize>,
    self_test: Option<PathBuf>,
}

fn usage() -> &'static str {
    "shuangji-backend-native [选项]\n\
  --host <addr>        监听地址（默认 127.0.0.1）\n\
  --port <port>        监听端口（默认 8787，与现有前端自动探测端口一致）\n\
  --root <dir>         项目根目录（默认自动探测仓库根）\n\
  --model <file>       运行时模型包路径（默认 <root>/web/big_model_runtime.bin.gz）\n\
  --provider <auto|cpu|gpu|npu>  计算设备选择（默认 auto；无 GPU/NPU 插件时诚实回退 CPU）\n\
  --plugin <file>      指定 ShuangjiAccel 原生加速插件（.so/.dylib/.dll，也可用 SHUANGJI_ACCEL_LIB）\n\
  --api-key <key>      可选 API Key（也可用 SHUANGJI_NATIVE_API_KEY 或 config.json backend.auth.apiKey）\n\
  --threads <n>        Rayon CPU 线程数（默认使用全部逻辑核）\n\
  --self-test <image>  只加载模型并预测单张图片，输出 JSON 后退出\n\
  --help               显示帮助"
}

fn parse_args() -> Result<Cli, String> {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut host = "127.0.0.1".to_string();
    let mut port: u16 = 8787;
    let mut root: Option<PathBuf> = std::env::var("SHUANGJI_ROOT").ok().map(PathBuf::from);
    let mut model: Option<PathBuf> = None;
    let mut provider = std::env::var("SHUANGJI_ACCEL_PROVIDER").unwrap_or_else(|_| "auto".to_string());
    let mut plugin: Option<String> = None;
    let mut api_key: Option<String> = std::env::var("SHUANGJI_NATIVE_API_KEY").ok().filter(|s| !s.trim().is_empty());
    let mut threads: Option<usize> = None;
    let mut self_test: Option<PathBuf> = None;
    let mut i = 0;
    while i < args.len() {
        let a = &args[i];
        let next = |i: usize| -> Result<String, String> {
            args.get(i + 1).cloned().ok_or_else(|| format!("选项 {a} 缺少参数"))
        };
        match a.as_str() {
            "--help" | "-h" => {
                println!("{}", usage());
                std::process::exit(0);
            }
            "--host" => { host = next(i)?; i += 1; }
            "--port" => { port = next(i)?.parse().map_err(|_| "端口必须是数字".to_string())?; i += 1; }
            "--root" => { root = Some(PathBuf::from(next(i)?)); i += 1; }
            "--model" => { model = Some(PathBuf::from(next(i)?)); i += 1; }
            "--provider" => { provider = next(i)?; i += 1; }
            "--plugin" => { plugin = Some(next(i)?); i += 1; }
            "--api-key" => { api_key = Some(next(i)?); i += 1; }
            "--threads" => {
                let n: usize = next(i)?.parse().map_err(|_| "threads 必须是数字".to_string())?;
                if n > 0 { threads = Some(n); }
                i += 1;
            }
            "--self-test" => { self_test = Some(PathBuf::from(next(i)?)); i += 1; }
            other => return Err(format!("未知选项：{other}")),
        }
        i += 1;
    }
    let root = root.unwrap_or_else(detect_root);
    let model = model.unwrap_or_else(|| root.join("web").join("big_model_runtime.bin.gz"));
    let api_key = match api_key {
        Some(v) => Some(v),
        None => read_config_api_key(&root),
    };
    Ok(Cli {
        host,
        port,
        root,
        model,
        provider: RequestedProvider::parse(&provider),
        plugin,
        api_key,
        threads,
        self_test,
    })
}

fn self_test(cli: &Cli, service: &NativeService) -> i32 {
    let img_path = match &cli.self_test {
        Some(p) => p,
        None => return 1,
    };
    let raw = match std::fs::read(img_path) {
        Ok(r) => r,
        Err(e) => {
            eprintln!("读取图片失败：{e}");
            return 2;
        }
    };
    let b64 = base64::engine::general_purpose::STANDARD.encode(&raw);
    match service.model_file_predict_json(&b64, 5) {
        Ok(mut v) => {
            if let Some(obj) = v.as_object_mut() {
                obj.insert("image".to_string(), json!(img_path));
            }
            println!("{}", serde_json::to_string_pretty(&v).unwrap_or_default());
            0
        }
        Err(e) => {
            eprintln!("预测失败：{e}");
            2
        }
    }
}

async fn shutdown_signal() {
    let ctrl_c = async {
        let _ = tokio::signal::ctrl_c().await;
    };
    #[cfg(unix)]
    let terminate = async {
        if let Ok(mut sig) = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate()) {
            sig.recv().await;
        } else {
            std::future::pending::<()>().await;
        }
    };
    #[cfg(not(unix))]
    let terminate = std::future::pending::<()>();
    tokio::select! {
        _ = ctrl_c => {},
        _ = terminate => {},
    }
}

#[tokio::main]
async fn main() {
    let cli = match parse_args() {
        Ok(c) => c,
        Err(e) => {
            eprintln!("参数错误：{e}\n\n{}", usage());
            std::process::exit(2);
        }
    };
    if let Some(n) = cli.threads {
        let _ = rayon::ThreadPoolBuilder::new().num_threads(n).build_global();
    }
    let service = match NativeService::load(
        cli.root.clone(),
        cli.model.clone(),
        cli.provider,
        cli.plugin.as_deref(),
        cli.api_key.clone(),
    ) {
        Ok(s) => Arc::new(s),
        Err(e) => {
            eprintln!("加载原生模型失败：{e}");
            std::process::exit(1);
        }
    };
    let load_ms = service.load_ms;
    if cli.self_test.is_some() {
        let rc = self_test(&cli, &service);
        std::process::exit(rc);
    }
    let app = native_router(service.clone());
    let addr: SocketAddr = match format!("{}:{}", cli.host, cli.port).parse() {
        Ok(a) => a,
        Err(e) => {
            eprintln!("监听地址非法：{e}");
            std::process::exit(2);
        }
    };
    let listener = match tokio::net::TcpListener::bind(addr).await {
        Ok(l) => l,
        Err(e) => {
            eprintln!("监听 {addr} 失败：{e}");
            std::process::exit(1);
        }
    };
    let accel = &service.engine.accel;
    eprintln!(
        "SHUANGJI_NATIVE_READY {}",
        json!({
            "addr": addr.to_string(),
            "root": cli.root,
            "model": cli.model,
            "model_load_ms": load_ms,
            "provider": accel.active_provider,
            "requested_provider": accel.caps.requested_provider,
            "selection_note": accel.caps.selection_note,
            "gpu_present": accel.caps.gpu.present,
            "npu_present": accel.caps.npu.present,
            "charset_size": service.engine.charset.len(),
            "groups": service.engine.group_count(),
            "extras": service.engine.extras.len(),
            "dim": service.engine.dim,
            "api_key_required": cli.api_key.is_some(),
            "library": "libshuangji_backend_native",
            "routes": ["/api/health","/api/state","/api/load_models","/api/providers","/api/native_accel/status","/api/native_accel/providers","/api/native_accel/score","/api/model_file_predict","/api/predict_multi","/api/predict_batch"],
        })
    );
    if let Err(e) = axum::serve(listener, app)
        .with_graceful_shutdown(shutdown_signal())
        .await
    {
        eprintln!("服务异常退出：{e}");
        std::process::exit(1);
    }
}
