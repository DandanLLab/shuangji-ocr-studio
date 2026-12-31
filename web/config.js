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
    "preferTeacherByDefault": true,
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
    }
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
      "refineEdgeWeight": 0.08,
      "refineHdWeight": 0.20,
      "refineHdMinGap": 0.05,
      "refineHdRescueTopN": 20,
      "refineHdRescueThreshold": 0.94,
      "refineHdRescueMargin": 0.08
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
    "honestMode": true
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
  }
};
