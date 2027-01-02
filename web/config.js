// 由根目录 config.json 同步生成（python3 tools/sync_config.py），file:// 离线可用
window.__SHUANGJI_CONFIG__ = {
  "version": 2,
  "description": "霜迹全量 JSON 配置表单：后端/端口/动态探测、前后端分离、双模型同步、前端识别与特征参数、置信区间、预处理默认参数、训练参数、模型与数据集路径、存储键名、同步限制。修改 config.json 后运行 python3 tools/sync_config.py 同步到 web/config.js。",
  "backend": {
    "host": "0.0.0.0",
    "port": 8787,
    "dynamicPort": true,
    "portRange": [
      8787,
      8899
    ],
    "publicUrl": "",
    "corsAllowOrigin": "*",
    "autoMergeModels": true,
    "preferTeacherByDefault": false,
    "fetchTimeoutMs": 60000,
    "detectTimeoutMs": 1200,
    "endpoints": {
      "health": "/api/health",
      "config": "/api/config",
      "state": "/api/state",
      "datasets": "/api/datasets",
      "saveDataset": "/api/save_dataset",
      "fonts": "/api/fonts",
      "fontFile": "/api/font_file",
      "loadModels": "/api/load_models",
      "bundle": "/api/frontend_bundle",
      "merge": "/api/merge",
      "trainWeights": "/api/train_weights",
      "convert": "/api/convert",
      "predictMulti": "/api/predict_multi"
    },
    "auth": {
      "enabled": true,
      "autoGenerate": true,
      "runtimeFile": "backend/runtime_auth.json",
      "headerName": "X-API-Key",
      "allowQueryKey": false,
      "tokenHeader": "Authorization",
      "publicPaths": [
        "/api/health"
      ],
      "protectPrefix": "/api/",
      "apiKeyConfigured": false
    },
    "native": {
      "enabled": true,
      "provider": "auto",
      "plugin": "",
      "model": "",
      "fallbackToPython": true,
      "routes": [
        "/api/health",
        "/api/state",
        "/api/load_models",
        "/api/providers",
        "/api/native_accel/status",
        "/api/native_accel/providers",
        "/api/native_accel/score",
        "/api/model_file_predict",
        "/api/predict_multi",
        "/api/predict_batch",
        "/api/feature_predict_batch",
        "/api/context/health",
        "/api/context/encode_block",
        "/api/context/decode_block",
        "/api/context/analyze",
        "/api/context/rescore",
        "/api/context/rescore_sequence"
      ]
    },
    "teacherUsage": "scoring_for_training"
  },
  "frontend": {
    "autoDetectBackend": true,
    "detectLoopback": true,
    "detectCurrentHost": true,
    "extraCandidates": [],
    "defaultBackend": "http://127.0.0.1:8787",
    "autoRecognizeDelayMs": 180,
    "autoLoadBigModel": true,
    "defaultConfidenceBand": "all",
    "confidenceBands": {
      "high": [
        85,
        100
      ],
      "mid": [
        60,
        85
      ],
      "low": [
        0,
        60
      ]
    },
    "candidateCount": 6,
    "refineCandidateCount": 8,
    "refineTriggerRatio": 0.86,
    "feature": {
      "size": 20,
      "innerPadding": 4,
      "inkThreshold": 20,
      "binaryThreshold": 70,
      "wGrayClean": 0.88,
      "wGrayLow": 0.85,
      "wGrayNoisy": 0.8,
      "refineRawWeight": 0.62,
      "refineCorrWeight": 0.18,
      "refineIouWeight": 0.12,
      "refineEdgeWeight": 0.08
    },
    "denoiseTemplates": [
      {
        "id": "v1-default",
        "name": "第一版默认（长图雪花轨迹）",
        "params": {
          "threshold": 128,
          "sliceCount": 0,
          "simThreshold": 0.62,
          "maxArea": 70,
          "neighborDenoise": 0,
          "cleanTraj": true,
          "cleanIsolated": true,
          "skipClean": true,
          "keepGlyph": true
        }
      },
      {
        "id": "square-single",
        "name": "方形单字雪花（第一版参数）",
        "params": {
          "threshold": 128,
          "sliceCount": 0,
          "simThreshold": 0.62,
          "maxArea": 55,
          "neighborDenoise": 0,
          "cleanTraj": true,
          "cleanIsolated": true,
          "skipClean": false,
          "keepGlyph": true
        }
      },
      {
        "id": "gentle",
        "name": "保笔画轻柔（低误删）",
        "params": {
          "threshold": 128,
          "sliceCount": 0,
          "simThreshold": 0.72,
          "maxArea": 45,
          "neighborDenoise": 0,
          "cleanTraj": true,
          "cleanIsolated": false,
          "skipClean": true,
          "keepGlyph": true
        }
      },
      {
        "id": "strong",
        "name": "强力去噪（噪点多）",
        "params": {
          "threshold": 128,
          "sliceCount": 0,
          "simThreshold": 0.52,
          "maxArea": 110,
          "neighborDenoise": 1,
          "cleanTraj": true,
          "cleanIsolated": true,
          "skipClean": false,
          "keepGlyph": true
        }
      }
    ],
    "apiKeyKey": "shuangji_backend_key",
    "modelLoad": {
      "resource": "./big_model_data.bin.gz",
      "fallbackEmbedded": true,
      "fallbackFile": "./big_model_data_fallback.js",
      "onlyForFileProtocol": true,
      "hideLocalModel": false,
      "hideLocalModelNote": "设为 true 时前端不加载任何本地大模型资源，只从后端加载模型；要真正不开源权重，分发时不要打包 web/big_model_data* 与 model/big_model.json"
    },
    "honestMode": true,
    "quantModels": {
      "defaultId": "raw",
      "storageKey": "shuangji_quant_model",
      "note": "全部量化参数/量化模型可选：默认 raw（未量化通用大模型，绝对保真）直接加载，不自动回退到其他量化档位或其他模型；用户手动选择哪一档就只加载哪一档，失败直接提示。",
      "variants": [
        {
          "id": "raw",
          "label": "未量化原始大模型（默认 · 绝对保真 · gzip 直读 / 内嵌原始回退）",
          "bits": 0,
          "nsub": 0,
          "k": 0,
          "file": "",
          "desc": "默认档：直接加载 web/big_model_data.bin.gz（gzip 无损，逐字节还原 model/big_model.json）；file:// 时按开关读取内嵌原始大模型资源；不自动回退到量化档位或其他小模型。",
          "raw": true
        },
        {
          "id": "pq8-40",
          "label": "8-bit · PQ 40×256（量化最高保真）",
          "bits": 8,
          "nsub": 40,
          "k": 256,
          "subdim": 10,
          "bytes": 14889654,
          "file": "./glyph_codec_data_pq8-40.js",
          "recon_cosine_mean": 0.9709822998642922,
          "recon_cosine_p05": 0.9518464863300323,
          "residual_count": 9204,
          "desc": "8-bit 索引 · 40 子空间 × 256 码字 · 残差 9204 条",
          "js_bytes": 19853248,
          "n_vectors": 246519
        },
        {
          "id": "pq6-40",
          "label": "6-bit · PQ 40×64（均衡增强）",
          "bits": 6,
          "nsub": 40,
          "k": 64,
          "subdim": 10,
          "bytes": 12347651,
          "file": "./glyph_codec_data_pq6-40.js",
          "recon_cosine_mean": 0.9515375238209963,
          "recon_cosine_p05": 0.9228496372699737,
          "residual_count": 9204,
          "desc": "6-bit 索引 · 40 子空间 × 64 码字 · 残差 9204 条",
          "js_bytes": 16463901,
          "n_vectors": 246519
        },
        {
          "id": "pq5-40",
          "label": "5-bit · PQ 40×32（轻量均衡）",
          "bits": 5,
          "nsub": 40,
          "k": 32,
          "subdim": 10,
          "bytes": 11102256,
          "file": "./glyph_codec_data_pq5-40.js",
          "recon_cosine_mean": 0.9340344285666943,
          "recon_cosine_p05": 0.8941069662570953,
          "residual_count": 9204,
          "desc": "5-bit 索引 · 40 子空间 × 32 码字 · 残差 9204 条",
          "js_bytes": 14803373,
          "n_vectors": 246519
        },
        {
          "id": "pq4-40",
          "label": "4-bit · PQ 40×16（超紧凑 · 最小体积）",
          "bits": 4,
          "nsub": 40,
          "k": 16,
          "subdim": 10,
          "bytes": 9863273,
          "file": "./glyph_codec_data_pq4-40.js",
          "recon_cosine_mean": 0.9099367628693581,
          "recon_cosine_p05": 0.8507293462753296,
          "residual_count": 9204,
          "desc": "4-bit 索引 · 40 子空间 × 16 码字 · 残差 9204 条",
          "js_bytes": 13151409,
          "n_vectors": 246519
        },
        {
          "id": "pq8-20",
          "label": "8-bit · PQ 20×256（高保真）",
          "bits": 8,
          "nsub": 20,
          "k": 256,
          "subdim": 20,
          "bytes": 9959260,
          "file": "./glyph_codec_data_pq8-20.js",
          "recon_cosine_mean": 0.925116512030363,
          "recon_cosine_p05": 0.8658907771110534,
          "residual_count": 9204,
          "desc": "8-bit 索引 · 20 子空间 × 256 码字 · 残差 9204 条",
          "js_bytes": 13279378,
          "n_vectors": 246519
        },
        {
          "id": "pq6-20",
          "label": "6-bit · PQ 20×64（均衡）",
          "bits": 6,
          "nsub": 20,
          "k": 64,
          "subdim": 20,
          "bytes": 8649860,
          "file": "./glyph_codec_data_pq6-20.js",
          "recon_cosine_mean": 0.8972376583516598,
          "recon_cosine_p05": 0.8141225427389145,
          "residual_count": 9204,
          "desc": "6-bit 索引 · 20 子空间 × 64 码字 · 残差 9204 条",
          "js_bytes": 11533506,
          "n_vectors": 246519
        },
        {
          "id": "pq5-20",
          "label": "5-bit · PQ 20×32（小体积）",
          "bits": 5,
          "nsub": 20,
          "k": 32,
          "subdim": 20,
          "bytes": 8020772,
          "file": "./glyph_codec_data_pq5-20.js",
          "recon_cosine_mean": 0.8786465438753367,
          "recon_cosine_p05": 0.7793320894241333,
          "residual_count": 9204,
          "desc": "5-bit 索引 · 20 子空间 × 32 码字 · 残差 9204 条",
          "js_bytes": 10694725,
          "n_vectors": 246519
        },
        {
          "id": "pq4-20",
          "label": "4-bit · PQ 20×16（超紧凑）",
          "bits": 4,
          "nsub": 20,
          "k": 16,
          "subdim": 20,
          "bytes": 7398067,
          "file": "./glyph_codec_data_pq4-20.js",
          "recon_cosine_mean": 0.8574471439272165,
          "recon_cosine_p05": 0.7361658841371537,
          "residual_count": 9204,
          "desc": "4-bit 索引 · 20 子空间 × 16 码字 · 残差 9204 条",
          "js_bytes": 9864453,
          "n_vectors": 246519
        }
      ],
      "fallbackOnFailure": false
    },
    "tesseractAux": {
      "enabled": false,
      "role": "teacher",
      "mode": "teacher-training-only",
      "oem": 1,
      "psm": "7",
      "maxChars": 48,
      "lowScoreThreshold": 0.8,
      "minGapThreshold": 0.06,
      "minCandScore": 0.25,
      "teacherPriorWeight": 0.12,
      "teacherLabelMinConf": 75,
      "hardCaseMining": true,
      "hardCaseMax": 200,
      "bboxVerify": true,
      "timeoutMs": 20000,
      "offlineBundle": "web/vendor/tesseract/offline_bundle.js",
      "vendorDir": "web/vendor/tesseract",
      "note": "Tesseract.js 教师模型：默认关闭、不加载；显式开启后仅用于教师打分、教师打标保存样本、难例挖掘与行/词框校验，只反哺数据集与训练，不改写运行时识别结果；仓库只带通用运行时、零 CDN、file:// 离线可用；不内置任何 .traineddata/.traineddata.gz 语言包模型，LSTM 模型需在页面手动选择载入（仅内存、不入库）。"
    }
  },
  "training": {
    "fontRenderSize": 110,
    "canvasSize": 160,
    "textX": 24,
    "textY": 18,
    "featureSize": 20,
    "innerPadding": 4,
    "harmonyWeights": [
      "Thin",
      "Light",
      "Regular",
      "Medium",
      "Semibold",
      "Bold",
      "Black"
    ],
    "harmonyPrototypeWeights": [
      "Thin",
      "Regular",
      "Bold",
      "Black"
    ],
    "misansWeights": [
      "Thin",
      "ExtraLight",
      "Light",
      "Normal",
      "Regular",
      "Medium",
      "Semibold",
      "Demibold",
      "Bold",
      "Heavy"
    ],
    "misansPrototypeWeights": [
      "Thin",
      "Regular",
      "Bold",
      "Heavy"
    ],
    "notoFonts": [
      {
        "id": "noto-sans-sc-regular",
        "path": "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "index": 2,
        "group": "sans"
      },
      {
        "id": "noto-sans-sc-bold",
        "path": "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "index": 2,
        "group": "sans"
      },
      {
        "id": "noto-serif-sc-regular",
        "path": "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "index": 2,
        "group": "serif"
      },
      {
        "id": "ukai-cn",
        "path": "/usr/share/fonts/truetype/arphic/ukai.ttc",
        "index": 0,
        "group": "kai"
      }
    ],
    "extraFontDir": "dataset/fonts/public_extra",
    "postTraining": {
      "enabled": true,
      "quickTrain": true,
      "saveSamplesOnAdjudicate": true,
      "distillOnlyWhenNoTeacher": true
    }
  },
  "paths": {
    "modelDir": "model",
    "datasetDir": "dataset",
    "fontDir": "dataset/fonts",
    "reportsDir": "reports",
    "bigModel": "model/big_model.json",
    "bigModelWeb": "web/big_model_data.js",
    "bigModelJson": "web/big_model_data.js",
    "indexHtml": "霜迹.html",
    "webDir": "web"
  },
  "storage": {
    "localStoreKey": "shuangji_ocr_studio_store_v2",
    "backendUrlKey": "shuangji_backend_url",
    "denoiseTemplatesKey": "snow_denoise_templates_v1",
    "trajDatasetKey": "shuangji_traj_dataset_v1"
  },
  "sync": {
    "dualModelState": true,
    "allowRemoteFrontend": true,
    "saveDatasetToServer": true,
    "maxSyncSamples": 5000,
    "remoteDatasetPrefix": "remote_",
    "autoMergeOnLoad": true
  },
  "recognition": {
    "note": "后端识别/去噪/轨迹参数：前端连上后端后自动跟随后端这份配置；纯离线时使用 frontend 里的预训练通用默认参数",
    "autoRecognizeDelayMs": 180,
    "candidateCount": 6,
    "confidenceBands": {
      "high": [
        85,
        100
      ],
      "mid": [
        60,
        85
      ],
      "low": [
        0,
        60
      ]
    },
    "feature": {
      "wGrayClean": 0.88,
      "wGrayLow": 0.85,
      "wGrayNoisy": 0.8
    },
    "source": "frontend-pretrained-default"
  },
  "repository": {
    "primary": "github",
    "github": "https://github.com/DandanLLab/shuangji-ocr-studio",
    "githubGit": "https://github.com/DandanLLab/shuangji-ocr-studio.git",
    "gitee": "https://gitee.com/DandanLLab/shuangji-ocr-studio",
    "giteeGit": "https://gitee.com/DandanLLab/shuangji-ocr-studio.git",
    "giteeAccountSuffix": "DandanLLab",
    "giteeMode": "pull_mirror",
    "giteeAutoSyncFromGithub": true,
    "localPushDefault": "origin",
    "note": "GitHub 为唯一主上游，本地代码只推 GitHub origin；Gitee 为只读镜像，由 Gitee 仓库镜像管理 Pull 方向自动从 GitHub 同步，不直接向 Gitee 推送。"
  }
};
